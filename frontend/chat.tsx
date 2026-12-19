import { Fragment, useEffect, useId, useRef, useState, type FormEvent } from 'react'
import { ArrowUpRight, MessageCircle, Send } from 'lucide-react'
import { api, safeLink } from './api'
import { Panel } from './ui'
import './chat.css'

type Id = string | number
type Citation = { label: string; url?: string | null; signal_id?: Id | null }
type Context = { signal_id?: Id; brief_id?: Id; simulation_id?: Id }
type Question = Context & { question: string }
type Reply = { answer: string; citations: Citation[]; suggestions: string[] }
type Turn = { request: Question; reply?: Reply }

const prompts = {
  workspace: ['What are the latest signals in Port Harcourt?', 'What sources are available?'],
  signal: ['What does this signal report?', 'How was it verified?'],
  brief: ['Summarize this brief in plain English.', 'What evidence supports this brief?', 'What is still uncertain?'],
  simulation: ['What changed in this simulation?', 'What assumptions does it use?', 'What are the limitations?'],
}

const vagueFollowup = /^(?:and |but )?(?:why|how so|what else|(?:(?:tell|show|give) me |explain )?(?:more(?: details)?|sources?|evidence|provenance|related signals|verification status))\s*[?.!]*$|\b(?:this|that|the same)\s+(?:signal|report|observation|event|source|record)\b|\b(?:it|that)\s+(?:happen|occur|mean|start|end)\b|\b(?:it|that|this)\s+(?:been\s+)?(?:reported|verified|confirmed|observed)\b|\b(?:about|verify|confirm|reported|caused|explain)\s+(?:it|that|this)\b|\bits\s+(?:source|evidence|location|status)\b/i

export function Chat({ signal_id, brief_id, simulation_id }: Context) {
  const [question, setQuestion] = useState('')
  const [turns, setTurns] = useState<Turn[]>([])
  const [pending, setPending] = useState(false)
  const [error, setError] = useState('')
  const activeRequest = useRef<AbortController | null>(null)
  const input = useRef<HTMLTextAreaElement>(null)
  const log = useRef<HTMLDivElement>(null)
  const inputId = useId()
  useEffect(() => () => { activeRequest.current?.abort(); activeRequest.current = null }, [])
  useEffect(() => { if (log.current) log.current.scrollTop = log.current.scrollHeight }, [turns])

  const context = brief_id != null ? 'brief' : simulation_id != null ? 'simulation' : signal_id != null ? 'signal' : 'workspace'
  const lastTurn = turns.at(-1)
  const lastReply = turns.reduce<Reply | undefined>((latest, turn) => turn.reply ?? latest, undefined)
  const recentSignal = lastReply?.citations.find(citation => citation.signal_id != null)?.signal_id
  const hasRecentSignal = context === 'workspace' && recentSignal != null
  const suggestions = [...(hasRecentSignal ? ['Tell me more about this signal.'] : []), ...(lastReply?.suggestions.length ? lastReply.suggestions : prompts[context])]

  async function send(text: string, retry?: Question) {
    if (activeRequest.current || !text.trim()) return
    const value = text.trim()
    const inferredSignal = hasRecentSignal && vagueFollowup.test(value) ? recentSignal : undefined
    const anchor = signal_id ?? inferredSignal
    const request = retry ?? { question: value, ...(brief_id != null ? { brief_id } : simulation_id != null ? { simulation_id } : anchor != null ? { signal_id: anchor } : {}) }
    const controller = new AbortController()
    activeRequest.current = controller
    setError(''); setPending(true)
    if (!retry) { setTurns(previous => [...previous, { request }]); setQuestion('') }
    input.current?.focus()
    try {
      const reply = await api<Reply>('/chat', { method: 'POST', body: JSON.stringify(request), signal: controller.signal })
      if (!controller.signal.aborted) setTurns(previous => [...previous.slice(0, -1), { request, reply }])
    } catch (cause) {
      if (!controller.signal.aborted) setError(cause instanceof Error ? cause.message : 'Could not get an answer. Please try again.')
    } finally {
      if (!controller.signal.aborted) { activeRequest.current = null; setPending(false) }
    }
  }

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    void send(question)
  }

  return <Panel title={context === 'brief' ? 'Ask about this brief' : context === 'simulation' ? 'Ask about this simulation' : 'Ask KITE'} subtitle={context === 'workspace' ? 'Ask in plain language and check the sources behind each answer.' : `Questions in this chat use the selected ${context}.`} action={<MessageCircle size={19} aria-hidden="true" />}>
    <div className="chat">
      {signal_id != null && <p className="chat-context"><a className="reference-link" href={`#signals?signal=${encodeURIComponent(signal_id)}`}>View selected signal</a> · <a className="reference-link" href="#chat">Ask without signal context</a></p>}
      <div className="chat-log" ref={log} role="log" aria-label="Conversation" tabIndex={0}>
        {turns.map(({ request, reply }, index) => <Fragment key={index}>
          <div className="chat-message chat-question"><strong>You</strong><p>{request.question}</p></div>
          {reply && <div className="chat-message chat-answer"><strong>KITE</strong><p>{reply.answer}</p>
            {reply.citations.length > 0 && <ul className="chat-citations" aria-label="Citations">{reply.citations.map((citation, i) => {
              const source = safeLink(citation.url)
              return <li key={i}><span>{citation.label}</span><div>
                {citation.signal_id != null && <a className="reference-link" href={`#signals?signal=${encodeURIComponent(citation.signal_id)}`} aria-label={`View signal: ${citation.label}`}>View signal</a>}
                {source && <a className="reference-link" href={source} target="_blank" rel="noreferrer" aria-label={`Open source: ${citation.label} (new tab)`}>Open source <ArrowUpRight size={12} aria-hidden="true" /></a>}
              </div></li>
            })}</ul>}
          </div>}
        </Fragment>)}
      </div>
      {pending && <p role="status" className="chat-context">Finding an answer…</p>}
      {error && <div className="chat-error"><p className="inline-error" role="alert">{error}</p>{lastTurn && <button className="button small" type="button" onClick={() => void send(lastTurn.request.question, lastTurn.request)}>Retry question</button>}</div>}
      <form className="chat-form" onSubmit={submit}>
        <label htmlFor={inputId}>Your question<textarea ref={input} id={inputId} value={question} onChange={event => setQuestion(event.target.value)} rows={2} maxLength={1000} placeholder="What would you like to know?" required /></label>
        <button className="button primary" disabled={pending || !question.trim()}><Send size={16} aria-hidden="true" /> Ask</button>
      </form>
      <div className="chat-prompts" role="group" aria-label="Suggested questions">{[...new Set(suggestions)].map(prompt => <button className="button small" type="button" key={prompt} disabled={pending} onClick={() => void send(prompt)}>{prompt}</button>)}</div>
    </div>
  </Panel>
}
