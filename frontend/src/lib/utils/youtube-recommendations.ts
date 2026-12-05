import type { StudyMaterial, Subject } from '@/lib/types/novastudy'

export interface YoutubeRecommendation {
  id: string
  subjectName: string
  topic: string
  reason: string
  query: string
}

type SubjectTopic = Pick<Subject, 'id' | 'name'>
type MaterialTopic = Pick<
  StudyMaterial,
  'id' | 'title' | 'file_name' | 'subject_id' | 'subject_name'
>

export function buildYoutubeRecommendations(
  materials: MaterialTopic[],
  subjects: SubjectTopic[],
  limit = 4
): YoutubeRecommendation[] {
  const subjectNames = new Map(subjects.map((subject) => [subject.id, subject.name.trim()]))
  const topics = materials
    .map((material) => {
      const topic = (material.title.trim() || material.file_name).replace(/\.[^.]+$/, '')
      const subjectName =
        material.subject_name?.trim() || subjectNames.get(material.subject_id) || ''
      return {
        id: `material-${material.id}`,
        subjectName,
        topic,
        reason: `Based on your study material: ${topic}`,
      }
    })
    .filter((material) => material.topic && material.subjectName)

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
      return {
        ...item,
        query: `${item.topic} ${item.subjectName} study lesson`.slice(0, 200),
      }
    })
}
