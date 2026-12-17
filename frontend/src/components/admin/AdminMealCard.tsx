// frontend/src/components/admin/AdminMealCard.tsx
// 백오피스 사진 한 장: 모델 후보, 사용자 선택, 지금 라벨을 보여 주고 정답 이름을 받아 저장 (api.md 14-2)
import { useId, useState } from "react";
import type { AdminMealItem, AdminMealLabel } from "../../api/admin";
import { adminApi } from "../../api/adminApi";
import { MealApiError, type Food } from "../../api/meals";
import Button from "../common/Button";
import Chip from "../common/Chip";
import Input from "../common/Input";
import MealPhoto from "../meal/MealPhoto";
import {
  labelBody,
  NAME_MAX,
  nameProblem,
  percent,
  quickNames,
} from "./adminLabel";

interface Props {
  item: AdminMealItem;
  foods: Food[];
  /** 저장이 끝나면 부모 목록의 그 카드 라벨을 바꿈 */
  onSaved: (mealId: number, label: AdminMealLabel) => void;
  /** 사진 주소(10분)가 지나서 못 불러오면 목록을 다시 받음 */
  onPhotoExpired: () => void;
}

const eatenText = (iso: string) =>
  new Date(iso).toLocaleString("ko-KR", {
    month: "numeric",
    day: "numeric",
    hour: "2-digit",
    minute: "2-digit",
  });

export default function AdminMealCard({
  item,
  foods,
  onSaved,
  onPhotoExpired,
}: Props) {
  const [name, setName] = useState(item.label?.name ?? "");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [saved, setSaved] = useState(false);
  const listId = useId();
  const problem = nameProblem(name);

  async function save() {
    if (problem) return;
    const body = labelBody(name);
    setBusy(true);
    setError(null);
    setSaved(false);
    try {
      const food = foods.find((f) => f.model_label === body.name); // 가짜 API만 씀 (진짜는 서버가 정함)
      onSaved(item.meal_id, await adminApi.putLabel(item.meal_id, body, food));
      setName(body.name);
      setSaved(true);
    } catch (err) {
      setError(
        err instanceof MealApiError
          ? err.message
          : "저장하지 못했어요. 다시 시도해 주세요.",
      );
    } finally {
      setBusy(false);
    }
  }

  return (
    <article className="admin-card" aria-labelledby={`${listId}-title`}>
      <MealPhoto src={item.image_url} onExpired={onPhotoExpired} />
      <div className="admin-card__body">
        <h2 id={`${listId}-title`} className="admin-card__title">
          식단 {item.meal_id}{" "}
          <span className="admin-card__time">{eatenText(item.eaten_at)}</span>
        </h2>
        <div className="admin-card__badges">
          {item.mismatch && (
            <span className="admin-badge admin-badge--warn">
              모델과 사용자 선택이 달라요
            </span>
          )}
          {item.status === "FAILED" && (
            <span className="admin-badge">분석 실패</span>
          )}
          {item.label && (
            <span className="admin-badge admin-badge--done">라벨 있음</span>
          )}
        </div>

        <dl className="admin-card__facts">
          <dt>모델 추측</dt>
          <dd>
            {item.candidates.length === 0
              ? "모델 답 없음"
              : item.candidates.map((c, i) => (
                  <span key={c.food_id} className="admin-card__candidate">
                    {c.name} {percent(c.score)}
                    {i < item.candidates.length - 1 && ", "}
                  </span>
                ))}
          </dd>
          <dt>사용자 선택</dt>
          <dd>{item.chosen_food?.name ?? "안 고름"}</dd>
          <dt>지금 정답</dt>
          <dd>
            {item.label
              ? `${item.label.name}${item.label.food ? "" : " (18종 밖)"}`
              : "없음"}
          </dd>
        </dl>

        {/* 저장 중에는 입력을 막음 : 응답이 새로 고른 이름을 덮어쓰지 않게 (#484 CodeRabbit) */}
        <fieldset className="admin-fieldset" disabled={busy}>
          {quickNames(item).length > 0 && (
            <div
              className="admin-card__quick"
              role="group"
              aria-label="빠르게 고르기"
            >
              {quickNames(item).map((n) => (
                <Chip
                  key={n}
                  mode="action"
                  className="admin-chip"
                  onClick={() => {
                    setName(n);
                    setSaved(false);
                  }}
                >
                  {n}
                </Chip>
              ))}
            </div>
          )}

          <Input
            label="정답 음식 이름"
            value={name}
            maxLength={NAME_MAX}
            list={`${listId}-foods`}
            placeholder="예: 쫀득이"
            hint="18종에 없는 음식도 이름 그대로 써 주세요"
            error={name.trim() ? (problem ?? undefined) : undefined}
            onChange={(e) => {
              setName(e.target.value);
              setSaved(false);
            }}
          />
          <datalist id={`${listId}-foods`}>
            {foods.map((f) => (
              <option key={f.id} value={f.model_label} />
            ))}
          </datalist>
        </fieldset>

        <Button
          fullWidth
          loading={busy}
          disabled={problem !== null}
          onClick={save}
        >
          {busy ? "저장하고 있어요" : item.label ? "정답 고치기" : "정답 저장"}
        </Button>
        {error && (
          <p className="meal-status meal-status--error" role="alert">
            {error}
          </p>
        )}
        {saved && (
          <p className="meal-status" role="status">
            저장했어요.
          </p>
        )}
      </div>
    </article>
  );
}
