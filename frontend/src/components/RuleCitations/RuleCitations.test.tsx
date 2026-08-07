import { fireEvent, render, screen } from '@testing-library/react'
import { describe, expect, it } from 'vitest'

import type { RulePassage, RulesAnswer } from '../../types/ai'
import { RuleCitations } from './RuleCitations'

const passages: RulePassage[] = [
  {
    rule_id: '78.7',
    topic: 'Space Combat',
    text: 'STEP 5-RETREAT: if there is still an eligible system, they must retreat.',
  },
]

function answer(over: Partial<RulesAnswer> = {}): RulesAnswer {
  return {
    answer: '',
    assumptions: [],
    rule_basis: [],
    caveats: [],
    citations: [],
    grounded: false,
    needs_exact_text: false,
    ...over,
  }
}

describe('RuleCitations', () => {
  it('renders cited rules as chips labelled with their topic', () => {
    render(
      <RuleCitations
        answer={answer({
          grounded: true,
          citations: [{ rule_id: '78.7', relevance: 'needs an eligible system' }],
        })}
        passages={passages}
      />,
    )
    expect(screen.getByText('Cited references')).toBeInTheDocument()
    expect(
      screen.getByRole('button', { name: /LRR 78\.7 · Space Combat/ }),
    ).toBeInTheDocument()
    expect(screen.getByText('needs an eligible system')).toBeInTheDocument()
    expect(screen.getByText(/Living Rules Reference 2\.0/)).toBeInTheDocument()
  })

  it('labels a technology citation by card name and attributes it to tech', () => {
    const techPassage: RulePassage[] = [
      {
        rule_id: 'Gravity Drive',
        topic: 'Gravity Drive',
        text: 'Apply +1 to the move value of 1 of your ships.',
        kind: 'technology',
      },
    ]
    render(
      <RuleCitations
        answer={answer({
          grounded: true,
          citations: [{ rule_id: 'Gravity Drive', relevance: 'the card asked about' }],
        })}
        passages={techPassage}
      />,
    )
    // Bare card name, no "LRR" prefix.
    const chip = screen.getByRole('button', { name: 'Gravity Drive' })
    expect(chip).toBeInTheDocument()
    expect(screen.queryByText(/LRR Gravity Drive/)).not.toBeInTheDocument()
    expect(screen.getByText(/technology card text/)).toBeInTheDocument()
    fireEvent.click(chip)
    expect(screen.getByText(/Apply \+1 to the move value/)).toBeInTheDocument()
  })

  it('expands and collapses the exact rule text on click', () => {
    render(
      <RuleCitations
        answer={answer({
          grounded: true,
          citations: [{ rule_id: '78.7', relevance: '' }],
        })}
        passages={passages}
      />,
    )
    const chip = screen.getByRole('button', { name: /LRR 78\.7/ })
    expect(screen.queryByText(/STEP 5-RETREAT/)).not.toBeInTheDocument()

    fireEvent.click(chip)
    expect(screen.getByText(/STEP 5-RETREAT/)).toBeInTheDocument()
    expect(chip).toHaveAttribute('aria-expanded', 'true')

    fireEvent.click(chip)
    expect(screen.queryByText(/STEP 5-RETREAT/)).not.toBeInTheDocument()
  })

  it('shows an ungrounded note (and no citations) when not grounded', () => {
    render(<RuleCitations answer={answer({ grounded: false })} passages={[]} />)
    expect(screen.getByText(/general knowledge/i)).toBeInTheDocument()
    expect(screen.queryByText('Cited references')).not.toBeInTheDocument()
  })

  it('disables a citation that has no matching passage text', () => {
    render(
      <RuleCitations
        answer={answer({
          grounded: true,
          citations: [{ rule_id: '99.9', relevance: '' }],
        })}
        passages={passages}
      />,
    )
    expect(screen.getByRole('button', { name: 'LRR 99.9' })).toBeDisabled()
  })
})
