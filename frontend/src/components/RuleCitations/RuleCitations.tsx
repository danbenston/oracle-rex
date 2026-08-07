import { useState } from 'react'

import type { RulePassage, RulesAnswer } from '../../types/ai'
import styles from './RuleCitations.module.css'

// Grounded Rules Q&A citations UX. Renders under the rules answer card: either
// the cited rules and technology cards as expandable chips (tap to reveal the
// exact text, which comes from the retrieved `passages`, never the model), or,
// for an ungrounded answer, a visible "answered from general knowledge" note so
// it never silently looks authoritative.

const isTech = (passage: RulePassage | undefined) => passage?.kind === 'technology'

// A cited passage's chip label: a bare card name for technology, else the
// LRR-prefixed rule number (with its topic when known).
function citationLabel(ruleId: string, passage: RulePassage | undefined): string {
  if (isTech(passage)) return ruleId // rule_id is the card name
  return passage?.topic ? `LRR ${ruleId} · ${passage.topic}` : `LRR ${ruleId}`
}

// Attribution reflects which corpora were actually cited (rules, tech, or both).
function attribution(cited: (RulePassage | undefined)[]): string {
  const sources: string[] = []
  if (cited.some((p) => !isTech(p))) sources.push('Living Rules Reference 2.0')
  if (cited.some((p) => isTech(p))) sources.push('technology card text')
  return `Source: ${sources.join(' · ')} · Fantasy Flight Games`
}

export interface RuleCitationsProps {
  answer: RulesAnswer
  passages: RulePassage[]
}

export function RuleCitations({ answer, passages }: RuleCitationsProps) {
  const [openId, setOpenId] = useState<string | null>(null)

  if (!answer.grounded) {
    return (
      <p className={styles.ungrounded} role="note">
        Answered from general knowledge; no matching reference text was found (this may
        be out-of-reference content such as faction abilities, leaders, or promissory
        notes).
      </p>
    )
  }

  if (answer.citations.length === 0) return null

  const byId = new Map(passages.map((p) => [p.rule_id, p]))
  const cited = answer.citations.map((c) => byId.get(c.rule_id))

  return (
    <div className={styles.citations}>
      <p className={styles.heading}>Cited references</p>
      <ul className={styles.list}>
        {answer.citations.map((citation) => {
          const passage = byId.get(citation.rule_id)
          const label = citationLabel(citation.rule_id, passage)
          const ruleText = passage?.text?.trim()
          const isOpen = openId === citation.rule_id
          return (
            <li key={citation.rule_id} className={styles.item}>
              <button
                type="button"
                className={styles.chip}
                aria-expanded={ruleText ? isOpen : undefined}
                disabled={!ruleText}
                onClick={() => setOpenId(isOpen ? null : citation.rule_id)}
              >
                {label}
              </button>
              {citation.relevance && (
                <span className={styles.relevance}>{citation.relevance}</span>
              )}
              {isOpen && ruleText && <p className={styles.ruleText}>{ruleText}</p>}
            </li>
          )
        })}
      </ul>
      <p className={styles.attribution}>{attribution(cited)}</p>
    </div>
  )
}
