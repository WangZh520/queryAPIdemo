import { marked } from 'marked'
import DOMPurify from 'dompurify'

/** Markdown → 安全的 HTML（marked 解析 + DOMPurify 清洗）。 */
export function renderMarkdown(md) {
  const raw = marked.parse(md || '', { gfm: true, breaks: false })
  return DOMPurify.sanitize(raw, { ADD_ATTR: ['target'] })
}
