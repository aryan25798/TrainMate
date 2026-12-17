import { Fragment, type ReactNode } from 'react';

function renderInline(text: string, keyPrefix: string): ReactNode[] {
  // Split on `code` and **bold** tokens safely without dangerouslySetInnerHTML
  const tokens = text.split(/(`[^`]+`|\*\*[^*]+\*\*)/g);
  return tokens.map((tok, idx) => {
    const key = `${keyPrefix}-${idx}`;
    if (tok.startsWith('`') && tok.endsWith('`') && tok.length >= 2) {
      return (
        <code
          key={key}
          className="mono"
          style={{
            background: 'var(--bg-subtle)',
            padding: '1px 5px',
            borderRadius: '4px',
            fontSize: '0.88em',
          }}
        >
          {tok.slice(1, -1)}
        </code>
      );
    }
    if (tok.startsWith('**') && tok.endsWith('**') && tok.length >= 4) {
      return <strong key={key}>{tok.slice(2, -2)}</strong>;
    }
    return <Fragment key={key}>{tok}</Fragment>;
  });
}

export function MarkdownContent({ content }: { content: string }) {
  if (!content) return null;

  const blocks = content.split(/```([\s\S]*?)```/g);
  return (
    <div className="message-prose" style={{ fontSize: 'var(--text-sm)' }}>
      {blocks.map((block, bIdx) => {
        if (bIdx % 2 === 1) {
          const lines = block.split('\n');
          const codeBody =
            lines.length > 1 && /^[a-z0-9_-]+$/i.test(lines[0].trim())
              ? lines.slice(1).join('\n')
              : block;
          return (
            <pre
              key={`code-${bIdx}`}
              className="mono"
              style={{
                background: 'var(--bg-subtle)',
                border: '1px solid var(--border-subtle)',
                borderRadius: 'var(--radius-md)',
                padding: 'var(--space-3)',
                overflowX: 'auto',
                fontSize: 'var(--text-xs)',
                margin: 'var(--space-2) 0',
              }}
            >
              <code>{codeBody.trim()}</code>
            </pre>
          );
        }

        const lines = block.split('\n');
        const elements: ReactNode[] = [];
        let listItems: string[] = [];
        let listOrdered = false;

        const flushList = (keySuffix: number) => {
          if (listItems.length === 0) return;
          const Tag = listOrdered ? 'ol' : 'ul';
          elements.push(
            <Tag
              key={`list-${bIdx}-${keySuffix}`}
              style={{
                margin: '6px 0',
                paddingLeft: '20px',
                display: 'flex',
                flexDirection: 'column',
                gap: '4px',
              }}
            >
              {listItems.map((item, i) => (
                <li key={i}>{renderInline(item, `li-${bIdx}-${keySuffix}-${i}`)}</li>
              ))}
            </Tag>,
          );
          listItems = [];
        };

        lines.forEach((rawLine, lIdx) => {
          const line = rawLine.trimEnd();
          const bulletMatch = line.match(/^\s*[-*]\s+(.*)$/);
          const orderedMatch = line.match(/^\s*\d+\.\s+(.*)$/);

          if (bulletMatch) {
            if (listItems.length > 0 && listOrdered) flushList(lIdx);
            listOrdered = false;
            listItems.push(bulletMatch[1]);
            return;
          }
          if (orderedMatch) {
            if (listItems.length > 0 && !listOrdered) flushList(lIdx);
            listOrdered = true;
            listItems.push(orderedMatch[1]);
            return;
          }

          flushList(lIdx);
          const trimmed = line.trim();
          if (!trimmed) return;

          if (trimmed.startsWith('### ')) {
            elements.push(
              <h4
                key={`h3-${bIdx}-${lIdx}`}
                style={{ margin: '10px 0 4px', fontSize: 'var(--text-sm)', fontWeight: 700 }}
              >
                {renderInline(trimmed.slice(4), `h3-${bIdx}-${lIdx}`)}
              </h4>,
            );
          } else if (trimmed.startsWith('## ')) {
            elements.push(
              <h3
                key={`h2-${bIdx}-${lIdx}`}
                style={{ margin: '12px 0 4px', fontSize: 'var(--text-base)', fontWeight: 700 }}
              >
                {renderInline(trimmed.slice(3), `h2-${bIdx}-${lIdx}`)}
              </h3>,
            );
          } else {
            elements.push(
              <p key={`p-${bIdx}-${lIdx}`} style={{ margin: '4px 0' }}>
                {renderInline(trimmed, `p-${bIdx}-${lIdx}`)}
              </p>,
            );
          }
        });
        flushList(lines.length);
        return <Fragment key={`blk-${bIdx}`}>{elements}</Fragment>;
      })}
    </div>
  );
}
