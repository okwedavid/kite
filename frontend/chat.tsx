import { Fragment, useEffect, useId, useLayoutEffect, useRef, useState, type FormEvent } from 'react'
import { Maximize2, MessageCircle, Send, X } from 'lucide-react'
import { useConversation, useScopedConversation, type ChatContext, type Conversation, type Reply } from './conversation'
import { MessageRenderer } from './message-renderer'
import { Panel } from './ui'
import './chat.css'

const prompts = {
  workspace: ['What are the latest signals in Port Harcourt?', 'What sources are available?'],
  signal: ['What does this signal report?', 'How was it verified?'],
  brief: ['Summarize this brief in plain English.', 'What evidence supports this brief?', 'What is still uncertain?'],
  simulation: ['What changed in this simulation?', 'What assumptions does it use?', 'What are the limitations?'],
}

const vagueFollowup = /^(?:and |but )?(?:why|how so|what else|(?:(?:tell|show|give) me |explain )?(?:more(?: details)?|sources?|evidence|provenance|related signals|verification status))\s*[?.!]*$|\b(?:this|that|the same)\s+(?:signal|report|observation|event|source|record)\b|\b(?:it|that)\s+(?:happen|occur|mean|start|end)\b|\b(?:it|that|this)\s+(?:been\s+)?(?:reported|verified|confirmed|observed)\b|\b(?:about|verify|confirm|reported|caused|explain)\s+(?:it|that|this)\b|\bits\s+(?:source|evidence|location|status)\b/i

type ScrollPosition = { current: { follow: boolean; top: number } }

function ChatSparkle() {
  return <svg className="chat-sparkle" viewBox="0 0 24 24" width="20" height="20" aria-hidden="true" fill="currentColor">
    <path d="M12 1 Q13 11 23 12 Q13 13 12 23 Q11 13 1 12 Q11 11 12 1 Z" />
  </svg>
}

function ChatBody({ conversation, signal_id, brief_id, simulation_id, position }: ChatContext & { conversation: Conversation; position?: ScrollPosition }) {
  const { turns, stream, draft, setDraft, send, history, reload } = conversation
  const input = useRef<HTMLTextAreaElement>(null)
  const log = useRef<HTMLDivElement>(null)
  const content = useRef<HTMLDivElement>(null)
  const localPosition = useRef({ follow: true, top: 0 })
  const scrollPosition = position ?? localPosition
  const inputId = useId()

  useLayoutEffect(() => {
    const viewport = log.current
    const messages = content.current
    if (!viewport || !messages) return
    if (!scrollPosition.current.follow) viewport.scrollTop = scrollPosition.current.top
    const follow = () => { if (scrollPosition.current.follow && viewport.clientHeight) viewport.scrollTop = viewport.scrollHeight }
    follow()
    if (typeof ResizeObserver === 'undefined') return
    const observer = new ResizeObserver(follow)
    observer.observe(viewport)
    observer.observe(messages)
    return () => observer.disconnect()
  }, [scrollPosition])

  const context = brief_id != null ? 'brief' : simulation_id != null ? 'simulation' : signal_id != null ? 'signal' : 'workspace'
  const lastTurn = turns.reduce<(typeof turns)[number] | undefined>((latest, turn) => turn.reply ? turn : latest, undefined)
  const lastReply = lastTurn?.reply
  const recentSignal = lastTurn?.context?.signal_id ?? lastReply?.citations.find(citation => citation.signal_id != null)?.signal_id
  const hasRecentSignal = context === 'workspace' && recentSignal != null
  const suggestions = [...(hasRecentSignal ? ['Tell me more about this signal.'] : []), ...(lastReply?.suggestions.length ? lastReply.suggestions : prompts[context])]
  const blocked = Boolean(stream) || history.loading

  function ask(text: string) {
    const anchor = signal_id ?? (hasRecentSignal && vagueFollowup.test(text.trim()) ? recentSignal : undefined)
    const scope = brief_id != null ? { brief_id } : simulation_id != null ? { simulation_id } : anchor != null ? { signal_id: anchor } : {}
    if (send(text, scope)) input.current?.focus({ preventScroll: true })
  }

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    ask(draft)
  }

  return <div className="chat">
    {signal_id != null && <p className="chat-context"><a className="reference-link" href={`#signals?signal=${encodeURIComponent(signal_id)}`}>View selected signal</a> · <a className="reference-link" href="#chat">Clear selected signal</a></p>}
    <div className="chat-log" ref={log} role="log" aria-label="Conversation" tabIndex={0} onScroll={event => {
      const viewport = event.currentTarget
      if (viewport.clientHeight) scrollPosition.current = { top: viewport.scrollTop, follow: viewport.scrollHeight - viewport.clientHeight - viewport.scrollTop < 24 }
    }}>
      <div className="chat-turns" ref={content}>
        {!turns.length && <p className="chat-context">{history.loading ? 'Loading conversation…' : 'Start with a question or pick a suggestion below.'}</p>}
        {turns.map(turn => {
          const isStreaming = stream?.id === turn.id
          const partial: Reply | undefined = isStreaming && stream.text ? { answer: stream.text, citations: [], suggestions: [] } : undefined
          const reply = turn.reply ?? partial
          return <Fragment key={turn.id}>
            <div className="chat-message chat-question"><strong className="chat-speaker">You</strong><p>{turn.question}</p></div>
            {(reply || isStreaming) && <div className="chat-message chat-answer" aria-live={isStreaming ? 'off' : undefined}>
              <div className="chat-answer-heading"><strong className="chat-speaker">KITE</strong>{isStreaming && <ChatSparkle />}{!reply && <span className="chat-context" aria-hidden="true">Finding an answer…</span>}</div>
              {reply && <MessageRenderer reply={reply} streaming={isStreaming} />}
            </div>}
            {!turn.reply && !isStreaming && <div className="chat-error">
              <p className="inline-error" role={turn.error ? 'alert' : undefined}>{turn.error ?? 'This question has no answer yet.'}</p>
              <button className="button small" type="button" disabled={blocked} onClick={() => { if (send(turn.question, {}, turn)) input.current?.focus({ preventScroll: true }) }}>Retry question</button>
            </div>}
          </Fragment>
        })}
      </div>
    </div>
    <p role="status" className="chat-visually-hidden">{stream ? 'Finding an answer…' : ''}</p>
    {history.error && <div className="chat-error"><p className="inline-error" role="alert">{history.error}</p><button className="button small" type="button" disabled={blocked} onClick={reload}>Reload history</button></div>}
    <div className="chat-prompts" role="group" aria-label="Suggested questions">{[...new Set(suggestions)].map(prompt => <button className="button small" type="button" key={prompt} disabled={blocked} onClick={() => ask(prompt)}>{prompt}</button>)}</div>
    <form className="chat-form" onSubmit={submit}>
      <label className="chat-visually-hidden" htmlFor={inputId}>Your question</label>
      <div className="chat-input">
        <div aria-hidden="true" className="chat-input-sizing">{draft}{'\u00a0'}</div>
        <textarea ref={input} id={inputId} value={draft} onChange={event => setDraft(event.target.value)} onKeyDown={event => {
          if (event.key !== 'Enter' || event.shiftKey || event.nativeEvent.isComposing || event.keyCode === 229) return
          event.preventDefault()
          if (!blocked && draft.trim()) event.currentTarget.form?.requestSubmit()
        }} rows={1} maxLength={1000} placeholder="What would you like to know?" required />
      </div>
      <button className="button" type="submit" disabled={blocked || !draft.trim()} aria-label="Ask"><Send size={16} aria-hidden="true" /></button>
    </form>
  </div>
}

function ScopedChat({ brief_id, simulation_id }: ChatContext) {
  const conversation = useScopedConversation()
  const scope = brief_id != null ? 'brief' : 'simulation'
  return <Panel title={`Ask about this ${scope}`} subtitle={`Questions in this chat use the selected ${scope}.`} action={<MessageCircle size={19} aria-hidden="true" />}>
    <ChatBody {...{ brief_id, simulation_id, conversation }} />
  </Panel>
}

function WorkspaceChat({ signal_id }: ChatContext) {
  const conversation = useConversation()
  const workspace = useRef<HTMLElement>(null)
  useLayoutEffect(() => {
    const section = workspace.current
    if (!section) return
    const viewport = window.visualViewport
    function fit() {
      if (!section) return
      const top = section.getBoundingClientRect().top + window.scrollY
      const bottom = viewport ? viewport.offsetTop + viewport.height : window.innerHeight
      section.style.setProperty('--chat-available-height', `${Math.max(164, Math.floor(bottom - top - 32))}px`)
    }
    fit()
    const observer = typeof ResizeObserver === 'function' ? new ResizeObserver(fit) : null
    for (const element of [section.previousElementSibling, document.querySelector('.sidebar'), document.querySelector('.topbar')]) {
      if (element) observer?.observe(element)
    }
    window.addEventListener('resize', fit)
    viewport?.addEventListener('resize', fit)
    viewport?.addEventListener('scroll', fit)
    return () => {
      observer?.disconnect()
      window.removeEventListener('resize', fit)
      viewport?.removeEventListener('resize', fit)
      viewport?.removeEventListener('scroll', fit)
    }
  }, [])
  return <section ref={workspace} className="chat-workspace" aria-label="Chat workspace">
    <ChatBody signal_id={signal_id} conversation={conversation} />
  </section>
}

export function Chat(context: ChatContext) {
  return context.brief_id != null || context.simulation_id != null ? <ScopedChat {...context} /> : <WorkspaceChat {...context} />
}

export function FloatingChat({ hidden, signalId }: { hidden: boolean; signalId: string }) {
  const conversation = useConversation()
  const [open, setOpen] = useState(false)
  const launcher = useRef<HTMLButtonElement>(null)
  const popup = useRef<HTMLElement>(null)
  const position = useRef({ follow: true, top: 0 })
  const id = useId()
  function close(restoreFocus = true) {
    setOpen(false)
    if (restoreFocus) {
      const button = launcher.current
      requestAnimationFrame(() => button?.focus({ preventScroll: true }))
    }
  }
  useEffect(() => {
    if (open && !hidden) popup.current?.querySelector('textarea')?.focus({ preventScroll: true })
  }, [open, hidden])

  return <div className="floating-chat" hidden={hidden}>
    <section id={id} ref={popup} className="panel floating-chat-panel" aria-label="KITE assistant" hidden={!open} onKeyDown={event => {
      if (event.key === 'Escape' && !event.nativeEvent.isComposing) { event.stopPropagation(); close() }
    }} onClick={event => {
      if (!event.defaultPrevented && !event.metaKey && !event.ctrlKey && !event.shiftKey && !event.altKey && event.target instanceof Element && event.target.closest('a[href^="#"]')) close(false)
    }}>
      <header className="panel-head"><div><h2>KITE assistant</h2><p>Ask a question from any screen.</p></div><div className="floating-chat-actions">
        <a className="button small" href={signalId ? `#chat?signal=${encodeURIComponent(signalId)}` : '#chat'} aria-label="Open full chat"><Maximize2 size={16} aria-hidden="true" /></a>
        <button className="button small" type="button" aria-label="Close assistant" onClick={() => close()}><X size={18} aria-hidden="true" /></button>
      </div></header>
      {open && !hidden && <ChatBody signal_id={signalId || undefined} conversation={conversation} position={position} />}
    </section>
    <button ref={launcher} className="button primary floating-chat-launcher" type="button" aria-controls={id} aria-expanded={open} aria-label="Open assistant" hidden={open} onClick={() => setOpen(true)}><MessageCircle size={20} aria-hidden="true" /> Ask KITE</button>
  </div>
}
