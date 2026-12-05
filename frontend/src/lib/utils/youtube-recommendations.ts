import type { MaterialChunk, StudyMaterial, Subject } from '@/lib/types/novastudy'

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
> & {
  chunks?: Array<Pick<MaterialChunk, 'section_title'>>
}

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
      const sectionHeadings = [
        ...new Set(
          (material.chunks || [])
            .map((chunk) => chunk.section_title?.trim())
            .filter((heading): heading is string => Boolean(heading)),
        ),
      ].slice(0, 3)
      const searchTopic = sectionHeadings.length
        ? `${sectionHeadings.join(' ')} ${topic}`
        : topic
      return {
        id: `material-${material.id}`,
        subjectName,
        topic,
        searchTopic,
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
        query: `${item.searchTopic} ${item.subjectName} lecture tutorial`.slice(0, 200),
      }
    })
}
