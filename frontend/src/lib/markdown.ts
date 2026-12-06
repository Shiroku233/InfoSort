import DOMPurify from "dompurify";
import { marked } from "marked";

export function mdToHtml(markdown: string): string {
  const normalized = markdown.replace(/\]\(\.\.\/assets\//g, "](/api/files/assets/");
  return DOMPurify.sanitize(marked.parse(normalized) as string);
}
