import type {
  MaterialChunk,
  MindMapDetail,
  StudyMaterial,
  Subject,
} from '@/lib/types/novastudy'

export interface YoutubeRecommendation {
  id: string
  subjectName: string
  sourceTitle: string
  topic: string
  query: string
}

type SubjectTopic = Pick<Subject, 'id' | 'name'>
type MaterialTopic = Pick<
  StudyMaterial,
  'id' | 'title' | 'file_name' | 'subject_id' | 'subject_name'
> & {
  chunks?: Array<Pick<MaterialChunk, 'section_title'>>
}
type MindMapTopic = Pick<MindMapDetail, 'material_id' | 'subject_id' | 'root_node'>

export function buildYoutubeRecommendations(
  materials: MaterialTopic[],
  subjects: SubjectTopic[],
  mindMaps: MindMapTopic[] = [],
  limit = 4
): YoutubeRecommendation[] {
  const subjectNames = new Map(subjects.map((subject) => [subject.id, subject.name.trim()]))
  const mapsByMaterial = new Map<string, MindMapTopic>()
  const mapsBySubject = new Map<string, MindMapTopic>()
  for (const mindMap of mindMaps) {
    if (mindMap.material_id && !mapsByMaterial.has(mindMap.material_id)) {
      mapsByMaterial.set(mindMap.material_id, mindMap)
    } else if (!mindMap.material_id && !mapsBySubject.has(mindMap.subject_id)) {
      mapsBySubject.set(mindMap.subject_id, mindMap)
    }
  }

  const topicGroups = materials.map((material) => {
    const sourceTitle = (material.title.trim() || material.file_name).replace(/\.[^.]+$/, '')
    const subjectName =
      material.subject_name?.trim() || subjectNames.get(material.subject_id) || ''
    const mindMap =
      mapsByMaterial.get(material.id) || mapsBySubject.get(material.subject_id)
    const nodeTopics =
      mindMap?.root_node.children.flatMap((branch) => {
        const branchLabel = branch.label.trim()
        const children = branch.children
          .map((node) => {
            const topic = node.label.trim()
            return { topic, searchTopic: `${topic} ${branchLabel}` }
          })
          .filter((node) => node.topic)
        if (children.length) return children
        return branchLabel ? [{ topic: branchLabel, searchTopic: branchLabel }] : []
      }) || []
    const sectionHeadings = [
      ...new Set(
        (material.chunks || [])
          .map((chunk) => chunk.section_title?.trim())
          .filter((heading): heading is string => Boolean(heading)),
      ),
    ].slice(0, 3)
    const topics = nodeTopics?.length
      ? nodeTopics
      : sectionHeadings.length
        ? sectionHeadings.map((heading) => ({ topic: heading, searchTopic: heading }))
        : [{ topic: sourceTitle, searchTopic: sourceTitle }]

    return topics.map(({ topic, searchTopic }, index) => {
      const mapContext = mindMap?.root_node.label.trim()
      const context =
        mapContext && !searchTopic.includes(mapContext) ? `${searchTopic} ${mapContext}` : searchTopic
      return {
        id: `material-${material.id}-topic-${index}`,
        subjectName,
        sourceTitle,
        topic,
        query: `${context} ${subjectName} lecture tutorial`.slice(0, 200),
      }
    })
  })

  const seen = new Set<string>()
  const recommendations: YoutubeRecommendation[] = []
  const maxRecommendations = Math.max(0, Math.floor(limit))
  for (let topicIndex = 0; recommendations.length < maxRecommendations; topicIndex += 1) {
    let foundTopic = false
    for (const topics of topicGroups) {
      const item = topics[topicIndex]
      if (!item || !item.subjectName) continue
      foundTopic = true
      const key = `${item.subjectName.toLowerCase()}:${item.topic.toLowerCase()}`
      if (seen.has(key)) continue
      seen.add(key)
      recommendations.push(item)
      if (recommendations.length >= maxRecommendations) break
    }
    if (!foundTopic) break
  }
  return recommendations
}
