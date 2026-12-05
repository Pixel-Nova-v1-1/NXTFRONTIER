import { describe, expect, it } from 'vitest'
import { buildYoutubeRecommendations } from './youtube-recommendations'

const subjects = [
  { id: 'math', name: 'Mathematics' },
  { id: 'biology', name: 'Biology' },
]

const materials = [
  {
    id: 'limits-notes',
    title: 'Limits & Continuity',
    file_name: 'limits.pdf',
    subject_id: 'math',
  },
]

describe('buildYoutubeRecommendations', () => {
  it('builds a YouTube API query from uploaded material and its subject', () => {
    const [recommendation] = buildYoutubeRecommendations(materials, subjects)

    expect(recommendation.topic).toBe('Limits & Continuity')
    expect(recommendation.subjectName).toBe('Mathematics')
    expect(recommendation.query).toBe('Limits & Continuity Mathematics study lesson')
  })

  it('limits video searches to four recent materials by default', () => {
    const recommendations = buildYoutubeRecommendations(
      Array.from({ length: 6 }, (_, index) => ({
        ...materials[0],
        id: `material-${index}`,
        title: `Lesson ${index}`,
      })),
      subjects,
    )

    expect(recommendations).toHaveLength(4)
  })

  it('returns no suggestions when the student has no materials', () => {
    expect(buildYoutubeRecommendations([], subjects)).toEqual([])
  })
})
