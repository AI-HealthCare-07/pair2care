// frontend/src/components/admin/FoodCandidateCard.tsx
// 새 음식 후보 하나: 사진 수, 식약처 식품코드와 1인분 영양값 입력 (api.md 14-4)
import { useState } from "react";
import type { FoodCandidateItem } from "../../api/admin";
import { adminApi } from "../../api/adminApi";
import { MealApiError } from "../../api/meals";
import Button from "../common/Button";
import Chip from "../common/Chip";
import Input from "../common/Input";
import { formFrom, NUTRIENT_FIELDS, toBody, type FoodForm } from "./adminFood";

interface Props {
  item: FoodCandidateItem;
  onSaved: (name: string, nutrition: FoodCandidateItem["nutrition"]) => void;
}

export default function FoodCandidateCard({ item, onSaved }: Props) {
  const [form, setForm] = useState<FoodForm>(() => formFrom(item));
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [saved, setSaved] = useState(false);

  function change(next: Partial<FoodForm>) {
    setForm((prev) => ({ ...prev, ...next }));
    setSaved(false);
  }

  async function save() {
    const result = toBody(form);
    if ("problem" in result) {
      setError(result.problem);
      return;
    }
    setBusy(true);
    setError(null);
    try {
      onSaved(
        item.name,
        await adminApi.putFoodCandidate(item.name, result.body),
      );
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
    <article className="admin-card admin-food">
      <div className="admin-food__head">
        <h2 className="admin-card__title">{item.name}</h2>
        <span className="admin-badge">사진 {item.photo_count}장</span>
        <span
          className={`admin-badge${item.nutrition ? " admin-badge--done" : ""}`}
        >
          {item.nutrition ? "영양 정보 있음" : "영양 정보 없음"}
        </span>
      </div>

      {/* 저장 중에는 입력을 막음 : 응답 전에 바꾼 값에 "저장했어요"가 붙지 않게 (#484 CodeRabbit) */}
      <fieldset className="admin-fieldset" disabled={busy}>
        <Input
          label="식약처 식품코드"
          value={form.mfds_code}
          maxLength={100}
          hint="식약처 통합식품영양성분DB(음식)의 식품코드. 값의 출처라 꼭 써 주세요"
          onChange={(e) => change({ mfds_code: e.target.value })}
        />

        <div className="admin-food__serving">
          <Input
            label="1인분 양"
            inputMode="decimal"
            value={form.serving_size}
            onChange={(e) => change({ serving_size: e.target.value })}
          />
          <div
            className="admin-food__unit"
            role="radiogroup"
            aria-label="1인분 단위"
          >
            {(["G", "ML"] as const).map((unit) => (
              <Chip
                key={unit}
                mode="radio"
                className="admin-chip"
                selected={form.serving_unit === unit}
                onClick={() => change({ serving_unit: unit })}
              >
                {unit === "G" ? "g" : "mL"}
              </Chip>
            ))}
          </div>
        </div>

        <fieldset className="admin-food__nutrients">
          <legend>1인분 영양값 (식약처에 값이 없으면 비워 두기)</legend>
          {NUTRIENT_FIELDS.map((f) => (
            <Input
              key={f.key}
              label={`${f.text} (${f.unit})`}
              inputMode="decimal"
              value={form.nutrients[f.key]}
              onChange={(e) =>
                change({
                  nutrients: { ...form.nutrients, [f.key]: e.target.value },
                })
              }
            />
          ))}
        </fieldset>
      </fieldset>

      <Button fullWidth loading={busy} onClick={save}>
        {busy
          ? "저장하고 있어요"
          : item.nutrition
            ? "영양 정보 고치기"
            : "영양 정보 저장"}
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
    </article>
  );
}
