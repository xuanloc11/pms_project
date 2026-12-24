import { useI18n } from '../../../shared/i18n/useI18n.js'

const characters = Array.from('search...')

export default function ThinkingProgress() {
  const { t } = useI18n()
  return (
    <div
      className="pms-chat-thinking"
      role="status"
      aria-live="polite"
      aria-label={t('chatbot.thinking')}
    >
      <span className="pms-chat-search-wave" aria-hidden="true">
        {characters.map((character, index) => (
          <span key={index} style={{ '--wave-delay': `${index * 70}ms` }}>
            {character}
          </span>
        ))}
      </span>
    </div>
  )
}
