import { describe, expect, it } from 'vitest'
import { buildYoutubeRecommendations } from './youtube-recommendations'

const subjects = [
  { id: 'math', name: 'Mathematics' },
  { id: 'biology', name: 'Biology' },
]

const gaps = [
  {
    concept_id: 'limits',
    concept_name: 'Limits & Continuity',
    subject_id: 'math',
    subject_name: 'Mathematics',
    reason: 'Mastery is still developing.',
  },
]

describe('buildYoutubeRecommendations', () => {
  it('prioritizes weak concepts and creates a YouTube search URL', () => {
    const [recommendation] = buildYoutubeRecommendations(gaps, subjects)

    expect(recommendation.topic).toBe('Limits & Continuity')
    expect(recommendation.subjectName).toBe('Mathematics')
    expect(new URL(recommendation.searchUrl).searchParams.get('search_query')).toBe(
      'Limits & Continuity Mathematics tutorial explained'
    )
  })

  it('falls back to the student’s subjects when there are no weak concepts', () => {
    const recommendations = buildYoutubeRecommendations([], subjects, 1)

    expect(recommendations).toHaveLength(1)
    expect(recommendations[0].topic).toBe('Mathematics')
    expect(recommendations[0].reason).toContain('Mathematics')
  })

  it('returns no suggestions when the student has no topics or subjects', () => {
    expect(buildYoutubeRecommendations([], [])).toEqual([])
  })
})
