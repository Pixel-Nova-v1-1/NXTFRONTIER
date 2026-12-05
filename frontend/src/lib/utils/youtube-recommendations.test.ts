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
    chunks: [
      { section_title: 'Squeeze Theorem', content: 'Full section text stays out of the query.' },
      { section_title: 'Continuity', content: 'More full section text.' },
    ],
  },
]

describe('buildYoutubeRecommendations', () => {
  it('builds search topics from mind-map nodes linked to the uploaded material', () => {
    const mindMaps = [
      {
        material_id: 'limits-notes',
        subject_id: 'math',
        root_node: {
          id: 'root',
          label: 'Limits & Continuity',
          summary: '',
          depth: 0,
          color_key: 'emerald',
          citations: [],
          children: [
            {
              id: 'limits',
              label: 'Limits',
              summary: '',
              depth: 1,
              color_key: 'emerald',
              citations: [],
              children: [
                {
                  id: 'squeeze',
                  label: 'Squeeze Theorem',
                  summary: '',
                  depth: 2,
                  color_key: 'emerald',
                  citations: [],
                  children: [],
                },
              ],
            },
            {
              id: 'continuity-properties',
              label: 'Continuity Properties',
              summary: '',
              depth: 1,
              color_key: 'emerald',
              citations: [],
              children: [
                {
                  id: 'continuity',
                  label: 'Continuity',
                  summary: '',
                  depth: 2,
                  color_key: 'emerald',
                  citations: [],
                  children: [],
                },
              ],
            },
          ],
        },
      },
    ]
    const recommendations = buildYoutubeRecommendations(materials, subjects, mindMaps)

    expect(recommendations.map((recommendation) => recommendation.topic)).toEqual([
      'Squeeze Theorem',
      'Continuity',
    ])
    expect(recommendations[0].query).toBe(
      'Squeeze Theorem Limits Limits & Continuity Mathematics lecture tutorial'
    )
    expect(recommendations[0].sourceTitle).toBe('Limits & Continuity')
  })

  it('round-robins topic searches across recent materials up to the API limit', () => {
    const recommendations = buildYoutubeRecommendations(
      [
        ...materials,
        {
          ...materials[0],
          id: 'limits-notes-2',
          title: 'Continuity notes',
          chunks: [],
        },
      ],
      subjects,
      [
        {
          material_id: 'limits-notes',
          subject_id: 'math',
          root_node: {
            id: 'root-1',
            label: 'Limits',
            summary: '',
            depth: 0,
            color_key: 'emerald',
            citations: [],
            children: [
              {
                id: 'one',
                label: 'Topic One',
                summary: '',
                depth: 1,
                color_key: 'emerald',
                citations: [],
                children: [],
              },
              {
                id: 'two',
                label: 'Topic Two',
                summary: '',
                depth: 1,
                color_key: 'emerald',
                citations: [],
                children: [],
              },
            ],
          },
        },
        {
          material_id: 'limits-notes-2',
          subject_id: 'math',
          root_node: {
            id: 'root-2',
            label: 'Continuity',
            summary: '',
            depth: 0,
            color_key: 'emerald',
            citations: [],
            children: [
              {
                id: 'three',
                label: 'Topic Three',
                summary: '',
                depth: 1,
                color_key: 'emerald',
                citations: [],
                children: [],
              },
              {
                id: 'four',
                label: 'Topic Four',
                summary: '',
                depth: 1,
                color_key: 'emerald',
                citations: [],
                children: [],
              },
            ],
          },
        },
      ],
    )

    expect(recommendations).toHaveLength(4)
    expect(recommendations.map((recommendation) => recommendation.topic)).toEqual([
      'Topic One',
      'Topic Three',
      'Topic Two',
      'Topic Four',
    ])
  })

  it('uses a subject-wide mind map when a material has no linked map', () => {
    const recommendations = buildYoutubeRecommendations(materials, subjects, [
      {
        material_id: null,
        subject_id: 'math',
        root_node: {
          id: 'root',
          label: 'Calculus',
          summary: '',
          depth: 0,
          color_key: 'emerald',
          citations: [],
          children: [
            {
              id: 'derivatives',
              label: 'Derivatives',
              summary: '',
              depth: 1,
              color_key: 'emerald',
              citations: [],
              children: [],
            },
          ],
        },
      },
    ])

    expect(recommendations[0].topic).toBe('Derivatives')
    expect(recommendations[0].query).toBe(
      'Derivatives Calculus Mathematics lecture tutorial'
    )
  })

  it('returns no suggestions when the student has no materials', () => {
    expect(buildYoutubeRecommendations([], subjects)).toEqual([])
  })
})
