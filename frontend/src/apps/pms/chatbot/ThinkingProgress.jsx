import { LoaderCircle, ClipboardList, Search, Layers, Check } from 'lucide-react'
import { useI18n } from '../../../shared/i18n/useI18n.js'

const stages = ['thinking', 'implement', 'research', 'localContext', 'result']
const icons = [LoaderCircle, ClipboardList, Search, Layers, Check]

export default function ThinkingProgress({ stage }) {
  const { t } = useI18n()
  const current = stage ?? 0
  const Icon = icons[current]
  return (
    <div
      className="pms-chat-thinking"
      role="status"
      aria-live="polite"
      aria-label={t('chatbot.thinking')}
    >
      <div className="pms-chat-thinking-caption">
        <Icon
          size={15}
          strokeWidth={1.4}
          aria-hidden="true"
          className={current === 0 ? 'is-spinning' : undefined}
        />
        <span>{t(`chatbot.progress.${stages[current]}`)}</span>
      </div>
    </div>
  )
}
