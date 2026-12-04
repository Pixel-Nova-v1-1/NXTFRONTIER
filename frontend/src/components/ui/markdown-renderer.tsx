'use client'

import ReactMarkdown from 'react-markdown'
import remarkCjkFriendly from 'remark-cjk-friendly'
import remarkGfm from 'remark-gfm'
import remarkMath from 'remark-math'
import rehypeKatex from 'rehype-katex'

import { MermaidBlock } from '@/components/ui/mermaid-block'
import { useThemeStore } from '@/lib/stores/theme-store'
import { KATEX_OPTIONS } from '@/lib/utils/katex-options'
import { oneDark as darkTheme } from 'react-syntax-highlighter/dist/esm/styles/prism'
import { oneLight as lightTheme } from 'react-syntax-highlighter/dist/esm/styles/prism'
// PrismLight with an explicit language set instead of the full Prism build:
// bundling every refractor grammar costs ~600KB of client JS. Unregistered
// languages fall back to unhighlighted text.
import SyntaxHighlighter from 'react-syntax-highlighter/dist/esm/prism-light'
import bash from 'react-syntax-highlighter/dist/esm/languages/prism/bash'
import c from 'react-syntax-highlighter/dist/esm/languages/prism/c'
import cpp from 'react-syntax-highlighter/dist/esm/languages/prism/cpp'
import csharp from 'react-syntax-highlighter/dist/esm/languages/prism/csharp'
import css from 'react-syntax-highlighter/dist/esm/languages/prism/css'
import diff from 'react-syntax-highlighter/dist/esm/languages/prism/diff'
import docker from 'react-syntax-highlighter/dist/esm/languages/prism/docker'
import go from 'react-syntax-highlighter/dist/esm/languages/prism/go'
import java from 'react-syntax-highlighter/dist/esm/languages/prism/java'
import javascript from 'react-syntax-highlighter/dist/esm/languages/prism/javascript'
import json from 'react-syntax-highlighter/dist/esm/languages/prism/json'
import jsx from 'react-syntax-highlighter/dist/esm/languages/prism/jsx'
import kotlin from 'react-syntax-highlighter/dist/esm/languages/prism/kotlin'
import markdown from 'react-syntax-highlighter/dist/esm/languages/prism/markdown'
import markup from 'react-syntax-highlighter/dist/esm/languages/prism/markup'
import php from 'react-syntax-highlighter/dist/esm/languages/prism/php'
import python from 'react-syntax-highlighter/dist/esm/languages/prism/python'
import r from 'react-syntax-highlighter/dist/esm/languages/prism/r'
import ruby from 'react-syntax-highlighter/dist/esm/languages/prism/ruby'
import rust from 'react-syntax-highlighter/dist/esm/languages/prism/rust'
import sql from 'react-syntax-highlighter/dist/esm/languages/prism/sql'
import swift from 'react-syntax-highlighter/dist/esm/languages/prism/swift'
import tsx from 'react-syntax-highlighter/dist/esm/languages/prism/tsx'
import typescript from 'react-syntax-highlighter/dist/esm/languages/prism/typescript'
import yaml from 'react-syntax-highlighter/dist/esm/languages/prism/yaml'

import { memo, useMemo, useRef } from 'react'
import type {ExtraProps} from 'react-markdown'
import type {ComponentProps, ElementType} from 'react'

const LANGUAGES = {
  bash, c, cpp, csharp, css, diff, docker, go, java, javascript, json, jsx,
  kotlin, markdown, markup, php, python, r, ruby, rust, sql, swift, tsx,
  typescript, yaml,
}
for (const [name, language] of Object.entries(LANGUAGES)) {
  SyntaxHighlighter.registerLanguage(name, language)
}

type Components = {
  [Key in Extract<ElementType, string>]?: ElementType<ComponentProps<Key> & ExtraProps>
}

const CLOSING_FENCE = /\n[ \t>]*(`{3,}|~{3,})[ \t]*$/
const FENCE_OR_MATH_SPLIT = /(```[\s\S]*?```|\$\$[\s\S]*?\$\$|\$[^\n$]+\$)/g
const ESCAPED_NEWLINE_RE =
  /\\r\\n|(?<![:\\])\\n(?!(?:eq|e|ot|abla|u|i|ewline|atural|less|gtr|sim|leq|geq|mid|subset|supset|in|parallel|vdash|vDash|exists|forall)\b)/g

/**
 * Unescape literal `\n` sequences emitted by double-escaped LLM JSON outputs
 * outside fenced code blocks and math expressions so headings, paragraphs,
 * and bullet lists render properly in ReactMarkdown.
 */
export function normalizeMarkdownEscapes(raw: string): string {
  if (!raw || (!raw.includes('\\n') && !raw.includes('\\r'))) {
    return raw
  }
  const parts = raw.split(FENCE_OR_MATH_SPLIT)
  for (let i = 0; i < parts.length; i += 2) {
    let seg = parts[i]
    seg = seg.replace(ESCAPED_NEWLINE_RE, '\n')
    seg = seg.replace(ESCAPED_NEWLINE_RE, '\n')
    parts[i] = seg
  }
  return parts.join('').replace(/\n{3,}/g, '\n\n')
}

// While an answer streams in, an unfinished fenced block runs to the end of the
// text. Only a block whose closing fence has arrived is complete enough to draw.
function isFenceClosed(markdown: string, node: ExtraProps['node']): boolean {
  const start = node?.position?.start.offset
  const end = node?.position?.end.offset
  if (start === undefined || end === undefined) {
    return true
  }
  return CLOSING_FENCE.test(markdown.slice(start, end))
}

// Memoized: each render parses the whole Markdown string again, which takes
// seconds for a long source. Parents such as the source chat page re-render on
// every chat state change while the text stays the same.
export const MarkdownRenderer = memo(function MarkdownRenderer({ children, components = {}}: { children: React.ReactNode , components?: Components }) {

  const { getEffectiveTheme } = useThemeStore()
  const isDark = getEffectiveTheme() === 'dark'
  const markdown = useMemo(() => normalizeMarkdownEscapes(String(children)), [children])

  // The `code` renderer reads the current text through a ref. React treats a
  // renderer with a new identity as a different component type and remounts
  // what it drew, so the renderer must not change when only the text does.
  const markdownRef = useRef(markdown)
  markdownRef.current = markdown

  // Stable between renders (it only changes with the theme). Built inline, the
  // `code` renderer was a new function on every render, which remounted
  // MermaidBlock and lost its diagram and its Show code / Show diagram state.
  // Callers that pass `components` inline do not affect this: only the entries
  // they override are replaced.
  const defaultComponents = useMemo<Components>(() => ({
            p: ({ children }) => <p className="mb-3 last:mb-0 leading-relaxed">{children}</p>,
            h1: ({ children }) => <h1 className="mb-3 mt-5 first:mt-0 text-lg font-semibold tracking-tight">{children}</h1>,
            h2: ({ children }) => <h2 className="mb-2.5 mt-4 first:mt-0 text-base font-semibold tracking-tight">{children}</h2>,
            h3: ({ children }) => <h3 className="mb-2 mt-3.5 first:mt-0 text-sm font-semibold">{children}</h3>,
            h4: ({ children }) => <h4 className="mb-2 mt-3 first:mt-0 text-sm font-medium">{children}</h4>,
            h5: ({ children }) => <h5 className="mb-1.5 mt-2.5 first:mt-0 text-xs font-semibold uppercase tracking-wide">{children}</h5>,
            h6: ({ children }) => <h6 className="mb-1.5 mt-2.5 first:mt-0 text-xs font-medium uppercase tracking-wide">{children}</h6>,
            li: ({ children }) => <li className="leading-relaxed [&>p]:mb-1.5 [&>p:last-child]:mb-0">{children}</li>,
            ul: ({ children }) => <ul className="mb-3 last:mb-0 list-disc pl-5 space-y-1.5">{children}</ul>,
            ol: ({ children }) => <ol className="mb-3 last:mb-0 list-decimal pl-5 space-y-1.5">{children}</ol>,
            blockquote: ({ children }) => (
              <blockquote className="my-3 border-l-2 border-primary/40 pl-3 italic text-muted-foreground">
                {children}
              </blockquote>
            ),
            hr: () => <hr className="my-4 border-border" />,
            table: ({ children }) => (
              <div className="my-4 overflow-x-auto">
                <table className="min-w-full border-collapse border border-border">{children}</table>
              </div>
            ),
            thead: ({ children }) => <thead className="bg-muted">{children}</thead>,
            tbody: ({ children }) => <tbody>{children}</tbody>,
            tr: ({ children }) => <tr className="border-b border-border">{children}</tr>,
            th: ({ children }) => <th className="border border-border px-3 py-2 text-left font-semibold">{children}</th>,
            td: ({ children }) => <td className="border border-border px-3 py-2">{children}</td>,
            code: ({ children, className, node }) => {
              const match = /language-(\w+)/.exec(className || '')
              const isBlock = match || String(children).includes('\n')
              if (!isBlock) {
                return <code className="bg-border rounded px-1 py-0.5">{children}</code>
              }
              const codeBlock = (
                <SyntaxHighlighter
                  language={match ? match[1] : 'text'}
                  style={isDark ? darkTheme : lightTheme}
                  PreTag="div"
                  className="text-sm border border-border max-w-full overflow-x-auto"
                >
                  {String(children)}
                </SyntaxHighlighter>
              )
              return match?.[1] === 'mermaid' && isFenceClosed(markdownRef.current, node) ? (
                <MermaidBlock source={String(children).trim()} isDark={isDark} codeBlock={codeBlock} />
              ) : (
                codeBlock
              )
            },
  }), [isDark])

  return (
    <div className="prose prose-sm prose-neutral dark:prose-invert max-w-none break-words prose-headings:font-semibold prose-a:text-primary prose-a:break-all prose-code:before:content-none prose-code:after:content-none prose-pre:p-0 prose-pre:bg-transparent prose-p:mb-4 prose-p:leading-7 prose-li:mb-2">
        <ReactMarkdown
          remarkPlugins={[remarkGfm, remarkCjkFriendly, remarkMath]}
          rehypePlugins={[[rehypeKatex, KATEX_OPTIONS]]}
          components={{ ...defaultComponents, ...components }}
        >
          {markdown}
        </ReactMarkdown>
      </div>
  )
})
