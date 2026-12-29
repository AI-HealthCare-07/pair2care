// frontend/src/components/prediction/DiseaseCard.tsx
// S-09 질환 카드 하나 (Figma M04): 결과 / 관리 중 / 계산 못 함.
// 결과 카드: 이름 · 단계 배지 · 게이지(점수 위치) · 낮음·주의·높음 · 단계별 한 줄 · 건강 나이 한 줄.
// 점수 숫자는 Figma처럼 화면에 안 쓰고 스크린리더만 읽음. 단계는 색과 글자를 같이 보여 줌 (색만으로 구분 X).
// 검진 줄(12/1, api.md 5-1): 넣은 검진 값마다 "검진 수치(날짜) 기준: 혈압은 고혈압 전단계 범위예요" + 기준표 주의·높음은 병원 확인 권유.
//   기준표 행이 없으면 S-07 링크(유효한 검진 없음 / 이 질환 항목이 빠짐). 모델 점수와 섞이지 않게 선으로 나눔 (wireframe.md S-09).
//   관리 중 카드도 검진 줄은 보임 (#203). 병원 권유·링크는 없음 (관리 문구 "담당 의료진과…"와 겹쳐서)

import { Link } from 'react-router-dom'
import { healthAgeLine, isLowButOlder } from '../../prediction/healthAge'
import {
  CHECKUP_PROMPT_TEXT,
  checkupHeading,
  DISEASE_LABEL,
  HEALTH_AGE_SURVEY_ONLY_NOTE,
  INDEX_NAME_BY_DISEASE,
  LEVEL_LABEL,
  LOW_BUT_OLDER_NOTE,
  MANAGED_MESSAGE,
  MANAGED_TITLE,
  MISSING_MESSAGE,
} from '../../prediction/labels'
import {
  CAUTION_MIN_SCORE,
  checkupLink,
  GAUGE_LABEL_PERCENT,
  gaugePercent,
  HIGH_MIN_SCORE,
  levelMessage,
  levelMessageTone,
  showsSurveyOnlyNote,
  type DiseaseCard as DiseaseCardData,
} from '../../prediction/view'
import { CheckupLines } from './CheckupLines'
import './prediction.css'

interface Props {
  card: DiseaseCardData
  checkedOn?: string | null // 검진 날짜 (5-2 checkup_bands.checked_on). 없으면 날짜 없이
}

export default function DiseaseCard({ card, checkedOn = null }: Props) {
  const name = DISEASE_LABEL[card.disease]
  const headingId = `pred-card-${card.disease}`

  if (card.kind === 'MANAGED') {
    return (
      <section className="pred-card" aria-labelledby={headingId}>
        <div className="pred-card__head">
          <h3 className="pred-card__name" id={headingId}>{name}</h3>
          <span className="pred-badge pred-badge--MANAGED">{MANAGED_TITLE}</span>
        </div>
        <p className="pred-card__note">{MANAGED_MESSAGE}</p>
        {card.lines.length > 0 && (
          <div className="pred-checkup">
            <p className="pred-checkup__heading">{checkupHeading(checkedOn)}</p>
            <CheckupLines lines={card.lines} showAdvice={false} />
          </div>
        )}
      </section>
    )
  }

  if (card.kind === 'MISSING') {
    return (
      <section className="pred-card" aria-labelledby={headingId}>
        <div className="pred-card__head">
          <h3 className="pred-card__name" id={headingId}>{name}</h3>
        </div>
        <p className="pred-card__note">{MISSING_MESSAGE}</p>
      </section>
    )
  }

  const { level, score, health_age } = card.model
  const percent = gaugePercent(score)
  const age = healthAgeLine(health_age)
  const checkupLevel = card.checkup?.level ?? null

  return (
    <section className="pred-card" aria-labelledby={headingId}>
      <div className="pred-card__head">
        <h3 className="pred-card__name" id={headingId}>{name}</h3>
        <span className={`pred-badge pred-badge--${level}`}>{LEVEL_LABEL[level]}</span>
      </div>

      {percent !== null && (
        <div className="pred-gauge" role="img" aria-label={`${INDEX_NAME_BY_DISEASE[card.disease]} ${score}점, ${LEVEL_LABEL[level]}`}>
          <div className="pred-gauge__track">
            {/* 단계 구분선 30 · 60 */}
            <span className="pred-gauge__divider" style={{ left: `${CAUTION_MIN_SCORE}%` }} />
            <span className="pred-gauge__divider" style={{ left: `${HIGH_MIN_SCORE}%` }} />
            <span className={`pred-gauge__marker pred-gauge__marker--${level}`} style={{ left: `${percent}%` }} />
          </div>
          {/* 글자는 단계 구간 가운데 (15 · 45 · 80%) */}
          <div className="pred-gauge__labels" aria-hidden="true">
            {(['LOW', 'CAUTION', 'HIGH'] as const).map((key) => (
              <span key={key} style={{ left: `${GAUGE_LABEL_PERCENT[key]}%` }}>
                {LEVEL_LABEL[key]}
              </span>
            ))}
          </div>
        </div>
      )}

      <p className={`pred-card__message pred-card__message--${levelMessageTone(level, checkupLevel)}`}>
        {levelMessage(level, checkupLevel)}
      </p>

      {age && (
        <p className="pred-card__note">
          건강 나이 <strong>{age.level}</strong>
          <br />
          {age.compareText}
        </p>
      )}
      {isLowButOlder(level, age) && <p className="pred-card__sub">{LOW_BUT_OLDER_NOTE}</p>}
      {/* 검진 줄이 같이 보일 때만: 건강 나이에는 검진 수치가 안 들어간다는 것 (11/30 확정, #211 리뷰로 기준표 행 → 검진 줄) */}
      {age && showsSurveyOnlyNote(card) && <p className="pred-card__sub">{HEALTH_AGE_SURVEY_ONLY_NOTE}</p>}

      {(card.lines.length > 0 || card.prompt) && (
        <div className="pred-checkup">
          {card.lines.length > 0 && <p className="pred-checkup__heading">{checkupHeading(checkedOn)}</p>}
          <CheckupLines lines={card.lines} showAdvice={card.showAdvice} />
          {card.prompt && (
            <Link className="pred-link" to={checkupLink(card.prompt.focus)}>
              {CHECKUP_PROMPT_TEXT[card.prompt.kind]}
              <span className="pred-link__chevron" aria-hidden="true">›</span>
            </Link>
          )}
        </div>
      )}
    </section>
  )
}
