// frontend/src/pages/AdminFoodsPage.tsx
// 백오피스 새 음식 후보 (api.md 14-3, 14-4, 12/17 결정 "영양 정보는 음식마다 한 번, 식약처 코드로")
// 사진 라벨 중 18종 밖 이름마다 식약처 식품코드와 1인분 영양값을 넣음. 총괄, 운영 관리자만 (서버가 403이면 안내만)
import { useCallback, useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";
import type { FoodCandidateItem } from "../api/admin";
import { adminApi } from "../api/adminApi";
import { MealApiError } from "../api/meals";
import TopBar from "../components/common/TopBar";
import AdminTabs from "../components/admin/AdminTabs";
import FoodCandidateCard from "../components/admin/FoodCandidateCard";
import "../components/meal/meal.css";
import "../components/admin/admin.css";

export default function AdminFoodsPage() {
  const navigate = useNavigate();
  const [items, setItems] = useState<FoodCandidateItem[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [forbidden, setForbidden] = useState(false);

  useEffect(() => {
    let ignore = false;
    adminApi.listFoodCandidates().then(
      (list) => {
        if (!ignore) setItems(list);
      },
      (err: unknown) => {
        if (ignore) return;
        if (err instanceof MealApiError && err.status === 403)
          setForbidden(true);
        else
          setError(
            err instanceof MealApiError
              ? err.message
              : "후보를 불러오지 못했어요.",
          );
      },
    );
    return () => {
      ignore = true;
    };
  }, []);

  const handleSaved = useCallback(
    (name: string, nutrition: FoodCandidateItem["nutrition"]) => {
      setItems(
        (prev) =>
          prev?.map((item) =>
            item.name === name ? { ...item, nutrition } : item,
          ) ?? prev,
      );
    },
    [],
  );

  return (
    <div className="meal-screen admin-screen">
      <TopBar title="새 음식 후보" onBack={() => navigate("/my")} />
      <main className="meal-page admin-page">
        {forbidden ? (
          <p className="meal-status" role="alert">
            이 화면을 볼 권한이 없어요. 총괄, 운영 관리자만 볼 수 있어요.
          </p>
        ) : (
          <>
            <AdminTabs />
            <p className="admin-page__intro">
              사진 라벨 중 18종에 없는 음식이에요. 식약처 식품코드와 1인분
              영양값을 음식마다 한 번 넣어 두면, 모델을 다시 학습할 때 새
              음식으로 넣는 근거가 돼요. 아직 서비스 화면에는 쓰지 않아요.
            </p>
            {error && (
              <p className="meal-status meal-status--error" role="alert">
                {error}
              </p>
            )}
            {items === null && !error && (
              <p className="meal-status">불러오고 있어요.</p>
            )}
            {items?.length === 0 && (
              <p className="meal-status">아직 18종 밖 라벨이 없어요.</p>
            )}
            <div className="admin-grid">
              {items?.map((item) => (
                <FoodCandidateCard
                  key={item.name}
                  item={item}
                  onSaved={handleSaved}
                />
              ))}
            </div>
          </>
        )}
      </main>
    </div>
  );
}
