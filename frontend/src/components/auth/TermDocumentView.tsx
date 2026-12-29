// frontend/src/components/auth/TermDocumentView.tsx
// 약관 전문 본문 (절 제목 + 문단). 제목(문서 이름)은 부르는 쪽(TermsPage 상단 바, TermsModal)이 그림
// emphasis 절은 민감정보, 보유 기간이라 굵은 글씨와 색 바탕으로 눈에 띄게 (개인정보 처리 방법에 관한 고시 4조, termsText.ts 주석)

import type { TermDocument } from '../../auth/termsText'
import './auth.css'

export default function TermDocumentView({ doc }: { doc: TermDocument }) {
  return (
    <div className="terms-doc">
      {doc.sections.map((section) => (
        <section key={section.title} className={`terms-doc__section${section.emphasis ? ' is-emphasis' : ''}`}>
          <h3 className="terms-doc__title">{section.title}</h3>
          {section.paragraphs.map((paragraph) => (
            <p key={paragraph}>{paragraph}</p>
          ))}
        </section>
      ))}
    </div>
  )
}
