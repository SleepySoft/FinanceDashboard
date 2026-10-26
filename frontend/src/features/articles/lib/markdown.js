// 轻量 Markdown 渲染器 — 覆盖文章常用语法：标题/粗斜体/行内代码/链接/图片/
// 无序有序列表(嵌套)/引用/围栏代码块/表格/分割线/段落。先整体转义再渲染，防注入。

const PH = '\uE000' // 私用区占位符，保护行内代码不被其它行内语法吃掉

function escapeHtml(s) {
  return s
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;')
    .replace(/'/g, '&#39;')
}

function inline(s) {
  // 先占位保护行内代码，再处理其余行内语法
  const codes = []
  s = s.replace(/`([^`]+)`/g, (_, c) => {
    codes.push(c)
    return `${PH}${codes.length - 1}${PH}`
  })
  s = s.replace(/!\[([^\]]*)\]\(([^)\s]+)\)/g, '<img alt="$1" src="$2" loading="lazy">')
  s = s.replace(/\[([^\]]+)\]\(([^)\s]+)\)/g, '<a href="$2" target="_blank" rel="noopener">$1</a>')
  s = s.replace(/\*\*([^*]+)\*\*/g, '<strong>$1</strong>')
  s = s.replace(/(^|[^*])\*([^*\n]+)\*/g, '$1<em>$2</em>')
  s = s.replace(/~~([^~]+)~~/g, '<del>$1</del>')
  s = s.replace(new RegExp(`${PH}(\\d+)${PH}`, 'g'), (_, i) => `<code>${codes[+i]}</code>`)
  return s
}

function renderTable(lines) {
  // lines = [表头, ...数据行]（调用方已跳过分隔行）
  const cells = (row) => row.trim().replace(/^\||\|$/g, '').split('|').map(c => c.trim())
  const header = cells(lines[0])
  const body = lines.slice(1)
  let html = '<table><thead><tr>' + header.map(h => `<th>${inline(h)}</th>`).join('') + '</tr></thead><tbody>'
  for (const row of body) {
    if (!row.includes('|')) continue
    html += '<tr>' + cells(row).map(c => `<td>${inline(c)}</td>`).join('') + '</tr>'
  }
  return html + '</tbody></table>'
}

function renderList(items) {
  // items: [{indent, ordered, text}]
  let html = ''
  let i = 0
  while (i < items.length) {
    const { indent, ordered } = items[i]
    const tag = ordered ? 'ol' : 'ul'
    html += `<${tag}>`
    while (i < items.length && items[i].indent === indent && items[i].ordered === ordered) {
      const text = items[i].text
      i++
      // 收集子层
      const subs = []
      while (i < items.length && items[i].indent > indent) {
        subs.push(items[i])
        i++
      }
      html += `<li>${inline(text)}${subs.length ? renderList(subs) : ''}</li>`
    }
    html += `</${tag}>`
  }
  return html
}

export function renderMarkdown(src) {
  const lines = escapeHtml(src || '').replace(/\r\n?/g, '\n').split('\n')
  const out = []
  let i = 0
  while (i < lines.length) {
    const line = lines[i]

    // 围栏代码块
    if (/^\s*```/.test(line)) {
      const buf = []
      i++
      while (i < lines.length && !/^\s*```/.test(lines[i])) {
        buf.push(lines[i])
        i++
      }
      i++ // 吃掉收尾 ```
      const lang = line.trim().slice(3).trim()
      out.push(`<pre class="code-block"${lang ? ` data-lang="${lang}"` : ''}><code>${buf.join('\n')}</code></pre>`)
      continue
    }

    // 表格
    if (/^\s*\|.*\|\s*$/.test(line) && i + 1 < lines.length && /^\s*\|[\s\-:|]+\|\s*$/.test(lines[i + 1])) {
      const buf = [line]
      i += 2
      while (i < lines.length && /^\s*\|.*\|\s*$/.test(lines[i])) {
        buf.push(lines[i])
        i++
      }
      out.push(renderTable(buf))
      continue
    }

    // 标题
    const h = line.match(/^(#{1,6})\s+(.*)$/)
    if (h) {
      const level = h[1].length
      out.push(`<h${level}>${inline(h[2])}</h${level}>`)
      i++
      continue
    }

    // 分割线
    if (/^\s*(-{3,}|\*{3,}|_{3,})\s*$/.test(line)) {
      out.push('<hr>')
      i++
      continue
    }

    // 引用（连续行合并）
    if (/^\s*&gt;\s?/.test(line)) {
      const buf = []
      while (i < lines.length && /^\s*&gt;\s?/.test(lines[i])) {
        buf.push(lines[i].replace(/^\s*&gt;\s?/, ''))
        i++
      }
      out.push(`<blockquote>${renderMarkdown(buf.join('\n'))}</blockquote>`)
      continue
    }

    // 列表（支持嵌套缩进）
    if (/^\s*([-*+]|\d+[.)])\s+/.test(line)) {
      const items = []
      while (i < lines.length && /^\s*([-*+]|\d+[.)])\s+/.test(lines[i])) {
        const m = lines[i].match(/^(\s*)([-*+]|\d+[.)])\s+(.*)$/)
        items.push({
          indent: m[1].replace(/\t/g, '  ').length,
          ordered: /^\d/.test(m[2]),
          text: m[3],
        })
        i++
      }
      out.push(renderList(items))
      continue
    }

    // 空行
    if (!line.trim()) {
      i++
      continue
    }

    // 段落
    const buf = [line]
    i++
    while (
      i < lines.length &&
      lines[i].trim() &&
      !/^\s*```/.test(lines[i]) &&
      !/^(#{1,6})\s/.test(lines[i]) &&
      !/^\s*([-*+]|\d+[.)])\s+/.test(lines[i]) &&
      !/^\s*&gt;/.test(lines[i]) &&
      !/^\s*\|.*\|\s*$/.test(lines[i]) &&
      !/^\s*(-{3,}|\*{3,}|_{3,})\s*$/.test(lines[i])
    ) {
      buf.push(lines[i])
      i++
    }
    out.push(`<p>${inline(buf.join(' '))}</p>`)
  }
  return out.join('\n')
}
