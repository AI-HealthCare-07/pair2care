// frontend/src/pages/AdminMealsPage.tsx
// 백오피스 식단 사진 라벨링 (api.md 14장, REQ-ADMIN-001, 12/16 멘토링 "휴먼 인 더 루프")
// 총괄, 운영 관리자만 (서버가 403이면 안내만, 조회 관리자도 403). 하단 탭 없음, 마이 화면에 링크 없이 주소로 들어옴.
import { useCallback, useEffect, useRef, useState } from "react";
import { useNavigate } from "react-router-dom";
import type {
  AdminMealItem,
  AdminMealLabel,
  LabeledFilter,
} from "../api/admin";
import { adminApi } from "../api/adminApi";
import { mealsApi } from "../api/mealsApi";
import { MealApiError, type Food } from "../api/meals";
import Button from "../components/common/Button";
import Chip from "../components/common/Chip";
import TopBar from "../components/common/TopBar";
import AdminMealCard from "../components/admin/AdminMealCard";
import AdminTabs from "../components/admin/AdminTabs";
import "../components/meal/meal.css";
import "../components/admin/admin.css";

const FILTERS: { value: LabeledFilter; text: string }[] = [
  { value: "unlabeled", text: "안 단 것" },
  { value: "labeled", text: "단 것" },
  { value: "all", text: "전부" },
];

export default function AdminMealsPage() {
  const navigate = useNavigate();
  const [filter, setFilter] = useState<LabeledFilter>("unlabeled");
  const [items, setItems] = useState<AdminMealItem[]>([]);
  const [nextBeforeId, setNextBeforeId] = useState<number | null>(null);
  const [foods, setFoods] = useState<Food[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [forbidden, setForbidden] = useState(false);
  // 사진 주소가 지나면 같은 거르기로 첫 쪽부터 다시 받음
  const [reloadKey, setReloadKey] = useState(0);
  // 거르기를 바꾸거나 다시 받으면 올라감. 늦게 온 이전 "더 보기" 응답은 버림 (#484 CodeRabbit)
  const generation = useRef(0);

  useEffect(() => {
    let ignore = false;
    adminApi
      .listMeals(filter)
      .then((page) => {
        if (ignore) return;
        setItems(page.items);
        setNextBeforeId(page.next_before_id);
        setError(null);
      })
      .catch((err: unknown) => {
        if (ignore) return;
        if (err instanceof MealApiError && err.status === 403)
          setForbidden(true);
        else
          setError(
            err instanceof MealApiError
              ? err.message
              : "사진을 불러오지 못했어요.",
          );
      })
      .finally(() => {
        if (!ignore) setLoading(false);
      });
    return () => {
      ignore = true;
    };
  }, [filter, reloadKey]);

  // 18종 이름은 자동 완성에만 씀. 못 받아도 저장할 수 있음 (음식은 서버가 이름으로 정함)
  useEffect(() => {
    mealsApi.listFoods().then(setFoods, () => setFoods([]));
  }, []);

  async function loadMore() {
    if (nextBeforeId === null) return;
    const requested = generation.current;
    setLoading(true);
    try {
      const page = await adminApi.listMeals(filter, nextBeforeId);
      if (requested !== generation.current) return;
      setItems((prev) => [...prev, ...page.items]);
      setNextBeforeId(page.next_before_id);
      setError(null);
    } catch (err) {
      if (requested !== generation.current) return;
      setError(
        err instanceof MealApiError
          ? err.message
          : "사진을 더 불러오지 못했어요.",
      );
    } finally {
      if (requested === generation.current) setLoading(false);
    }
  }

  const handleSaved = useCallback((mealId: number, label: AdminMealLabel) => {
    // 저장한 카드는 거르기와 상관없이 그 자리에 둠 (바로 사라지면 고치기 어려움). 다시 불러오면 정리됨
    setItems((prev) =>
      prev.map((item) => (item.meal_id === mealId ? { ...item, label } : item)),
    );
  }, []);

  // 불러오는 중 표시는 바꾸는 쪽에서 켬 (effect 안에서 바로 setState 하지 않게)
  function changeFilter(value: LabeledFilter) {
    if (value === filter) return;
    generation.current += 1;
    setLoading(true);
    setFilter(value);
  }

  const handleExpired = useCallback(() => {
    generation.current += 1;
    setLoading(true);
    setReloadKey((k) => k + 1);
  }, []);

  if (forbidden) {
    return (
      <div className="meal-screen admin-screen">
        <TopBar title="사진 라벨링" onBack={() => navigate("/home")} />
        <main className="meal-page admin-page">
          <p className="meal-status" role="alert">
            이 화면을 볼 권한이 없어요. 총괄, 운영 관리자만 볼 수 있어요.
          </p>
        </main>
      </div>
    );
  }

  return (
    <div className="meal-screen admin-screen">
      <TopBar title="사진 라벨링" onBack={() => navigate("/my")} />
      <main className="meal-page admin-page">
        <AdminTabs />
        <p className="admin-page__intro">
          모델이 틀린 사진에 정답을 달아 주세요. 모아서 모델을 다시 재고
          학습해요. 팀 테스트 계정 사진만 보여요.
        </p>

        <div
          className="admin-page__filters"
          role="radiogroup"
          aria-label="라벨 거르기"
        >
          {FILTERS.map((f) => (
            <Chip
              key={f.value}
              mode="radio"
              selected={filter === f.value}
              onClick={() => changeFilter(f.value)}
            >
              {f.text}
            </Chip>
          ))}
        </div>

        {error && (
          <p className="meal-status meal-status--error" role="alert">
            {error}
          </p>
        )}
        {!loading && !error && items.length === 0 && (
          <p className="meal-status">보여 줄 사진이 없어요.</p>
        )}

        <div className="admin-grid">
          {items.map((item) => (
            <AdminMealCard
              key={item.meal_id}
              item={item}
              foods={foods}
              onSaved={handleSaved}
              onPhotoExpired={handleExpired}
            />
          ))}
        </div>

        {loading && <p className="meal-status">불러오고 있어요.</p>}
        {!loading && nextBeforeId !== null && (
          <Button
            variant="secondary"
            fullWidth
            className="admin-page__more"
            onClick={loadMore}
          >
            더 보기
          </Button>
        )}
      </main>
    </div>
  );
}
