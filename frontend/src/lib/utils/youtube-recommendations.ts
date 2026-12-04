import type { KnowledgeGap, Subject } from '@/lib/types/novastudy'

export interface YoutubeRecommendation {
  id: string
  subjectName: string
  topic: string
  reason: string
  searchUrl: string
}

type GapTopic = Pick<KnowledgeGap, 'concept_id' | 'concept_name' | 'subject_name' | 'reason'>
type SubjectTopic = Pick<Subject, 'id' | 'name'>

export function buildYoutubeRecommendations(
  weakConcepts: GapTopic[],
  subjects: SubjectTopic[],
  limit = 4
): YoutubeRecommendation[] {
  const focusTopics = weakConcepts
    .map((gap) => ({
      id: `concept-${gap.concept_id}`,
      subjectName: gap.subject_name.trim(),
      topic: gap.concept_name.trim(),
      reason: gap.reason.trim() || 'Picked from a concept that needs more practice.',
    }))
    .filter((gap) => gap.topic && gap.subjectName)

  const topics =
    focusTopics.length > 0
      ? focusTopics
      : subjects
      .map((subject) => ({
        id: `subject-${subject.id}`,
        subjectName: subject.name.trim(),
        topic: subject.name.trim(),
        reason: `Explore a video lesson for ${subject.name.trim()}.`,
      }))
      .filter((subject) => subject.topic)

  const seen = new Set<string>()
  return topics
    .filter((item) => {
      const key = `${item.subjectName.toLowerCase()}:${item.topic.toLowerCase()}`
      if (seen.has(key)) return false
      seen.add(key)
      return true
    })
    .slice(0, Math.max(0, Math.floor(limit)))
    .map((item) => {
      const query = `${item.topic} ${item.subjectName} tutorial explained`
      const searchParams = new URLSearchParams({ search_query: query })

      return {
        ...item,
        searchUrl: `https://www.youtube.com/results?${searchParams.toString()}`,
      }
    })
}
