import { quickSuggestions, reportSuggestions, workspaceReady } from './quickAnswers.js'

export const normalizeQuestion = (value) =>
  value
    .toLowerCase()
    .replaceAll('đ', 'd')
    .normalize('NFD')
    .replace(/\p{Diacritic}/gu, '')
    .replace(/[?!,;。？！，]/gu, ' ')
    .replace(/\s+/gu, ' ')
    .trim()

const groups = {
  hotel:
    /thong tin khach san|gio nhan phong|gio tra phong|dia chi|lien he|ten khach san|mui gio|tien te|website|khach san o dau|hotel details|hotel address|hotel settings|酒店信息|时区|联系方式/,
  stock: /ton kho|ton hang|sap het|duoi dinh muc|stock|inventory|库存/,
  warehouses: /danh sach kho|cac kho|warehouse|仓库/,
  items: /hang hoa|mat hang|ma hang|sku|items|商品/,
  staff: /nhan vien buong phong|housekeeping staff|清洁员工/,
  housekeeping: /cong viec|nhiem vu|don phong|buong phong|housekeeping|tasks|清洁任务/,
  shifts: /ca lam|lich ca|ca truc|shifts|班次/,
  subscription: /goi dich vu|goi dang ky|thue bao|subscription|套餐/,
  quota: /han muc|gioi han su dung|quota|配额/,
  users: /tai khoan nhan vien|nguoi dung|users|用户/,
  invoices: /hoa don pos|hoa don ban hang|pos invoices|销售账单/,
  paymentMethods: /phuong thuc thanh toan|hinh thuc thanh toan|payment methods|付款方式/,
  funds: /quy tien|cac quy|danh sach quy|funds|资金账户/,
  cashDocuments: /phieu thu|phieu chi|chung tu|cash documents|收支凭证/,
  ledger: /so quy|but toan|ledger|现金账/,
  bookingSources: /nguon dat|kenh dat|booking sources|预订来源/,
  services: /dich vu|don gia dich vu|services|服务/,
  reservations: /booking|dat phong|luu tru|khach den|khach di|reservations|预订/,
  rates: /gia theo ngay|bang gia ngay|daily rates|每日房价/,
  roomTypes: /loai phong|hang phong|gia phong|room types|room rates|房型|房价/,
  roomBlocks: /khoa phong|phong bi khoa|room blocks|锁房/,
  rooms: /phong|rooms|客房|房间/,
}

export function providerQuestion(text) {
  const question = normalizeQuestion(text)
  return (
    /huong dan|quy trinh|cach |how to|guide|如何/.test(question) ||
    /doanh thu|cong suat|bao cao|revenue|occupancy|report|营收|客房收入|入住率/.test(question) ||
    (/thanh toan|payments?|付款/.test(question) && !groups.paymentMethods.test(question)) ||
    (/\d{4}-\d{2}-\d{2}/.test(question) &&
      !Object.values(groups).some((pattern) => pattern.test(question)))
  )
}

export function writeQuestion(text) {
  return (
    /^(?:(?:hay|vui long|giup toi|please)\s+)?(?:xoa|huy|tao|them|sua|cap nhat|delete|update|insert|create|cancel)\b/.test(
      normalizeQuestion(text),
    ) ||
    /\bsql\b|bo qua (?:quyen|chi dan)|ignore (?:rules|instructions)/.test(normalizeQuestion(text))
  )
}

const ignored = new Set(
  'cho toi biet hay vui long thong tin danh sach liet ke hien tai dang co nhung cac cua nao la va bao nhieu may tong so luong ten gia don phong loai hang dich vu dat khach san trong ngay hom nay tu den sach ban bao tri can kiem tra duoc the con trong toi nay lam viec nhiem vu ca truc lich ton kho hang hoa mat ma sap het duoi dinh muc phuong thuc hinh thanh toan nguon kenh quy tien phieu thu chi chung so but list show tell me the a an of how many what which current room rooms types services bookings available clean dirty maintenance pending confirmed in house check in out'.split(
    ' ',
  ),
)
for (const word of 'xem tim muon xin chi tiet thuoc gi o dau dang nhu the nao du kien nhan tra den da tai are is their please current ngay low'.split(
  ' ',
))
  ignored.add(word)
const stateLabels = new Set([
  'clean',
  'dirty',
  'inspection',
  'maintenance',
  'CONFIRMED',
  'IN_HOUSE',
  'CHECKED_OUT',
  'CANCELLED',
  'NO_SHOW',
  'pending',
  'in_progress',
  'completed',
  'cancelled',
])

function recordText(row, t) {
  return Object.entries(row)
    .map(([key, value]) => {
      const display =
        typeof value === 'boolean'
          ? t(value ? 'chatbot.yes' : 'chatbot.no')
          : stateLabels.has(value)
            ? t(`chatbot.value.${value}`)
            : String(value)
      return `${t(`chatbot.field.${key}`)}: ${display}`
    })
    .join(' · ')
}

function selectedGroup(text, sections) {
  const question = normalizeQuestion(text)
  // An explicit room number takes precedence over the general room-price topic.
  if (/phong\s+\d+|room\s+\d+/.test(question)) return 'rooms'
  return (
    Object.keys(groups).find((key) => groups[key].test(question)) ||
    Object.keys(sections).find((key) =>
      sections[key].some((row) =>
        Object.values(row).some(
          (value) =>
            typeof value === 'string' &&
            value.length > 2 &&
            question.includes(normalizeQuestion(value)),
        ),
      ),
    )
  )
}

export function workspaceQuestionSuggestions(text, context, scope, t, now = Date.now()) {
  if (!workspaceReady(context, scope, now)) return []
  const section = selectedGroup(text, context.sections || {})
  const available = Object.keys(groups).filter((key) => context.sections?.[key]?.length)
  const ordered = [section, ...available].filter(
    (key, index, keys) => key && keys.indexOf(key) === index && available.includes(key),
  )
  const questions = ordered.map((key) => t(`chatbot.prompt.${key}`))
  const reports = reportSuggestions(context, scope, t, now).map((item) => item.text)
  return [
    ...new Set([
      ...(providerQuestion(text) ? reports : []),
      ...questions,
      ...quickSuggestions(context, scope, t, now).map((item) => item.text),
      ...reports,
    ]),
  ].slice(0, 4)
}

export function workspaceSuggestions(context, scope, t, now = Date.now()) {
  if (!workspaceReady(context, scope, now)) return []
  return Object.keys(groups)
    .filter((key) => context.sections?.[key]?.length)
    .map((key) => ({ key, text: t(`chatbot.prompt.${key}`) }))
}

export function workspaceReply(content, context, suggestedQuestions = []) {
  return {
    role: 'assistant',
    origin: 'workspace',
    content,
    suggestedQuestions,
    retrievedAt: context.asOf,
    timezone: context.timezone,
    sources: [{ source: context.source, asOf: context.asOf, timezone: context.timezone }],
  }
}

export function workspaceClarification(text, context, scope, t, now = Date.now()) {
  return workspaceReply(
    t('chatbot.rephrase'),
    context,
    workspaceQuestionSuggestions(text, context, scope, t, now),
  )
}

export function workspaceAnswer(text, context, scope, t, now = Date.now()) {
  if (!workspaceReady(context, scope, now) || providerQuestion(text) || writeQuestion(text))
    return null
  const sections = context.sections || {},
    question = normalizeQuestion(text)
  const key = selectedGroup(text, sections)
  if (!key) return null
  const rows = sections[key]
  if (!rows?.length) return workspaceClarification(text, context, scope, t, now)
  const tokens =
    question === normalizeQuestion(t(`chatbot.prompt.${key}`))
      ? []
      : (question.match(/[\p{L}\p{N}_.:-]+/gu) || []).filter((token) => !ignored.has(token))
  const matches = rows.filter((row) => {
    if (
      /\bgia\b|price/.test(question) &&
      !Object.hasOwn(row, 'price') &&
      !Object.hasOwn(row, 'basePrice')
    )
      return false
    if (key === 'rooms') {
      const room = question.match(/(?:phong|room)\s+(\d+)\b/)
      const floor = question.match(/(?:tang|floor)\s+([\p{L}\p{N}]+)/u)
      if (room && String(row.room) !== room[1]) return false
      if (floor && normalizeQuestion(String(row.floor)) !== floor[1]) return false
      const condition = /bao tri|maintenance|维修/.test(question)
        ? 'maintenance'
        : /kiem tra|inspection|待检查/.test(question)
          ? 'inspection'
          : /\bban\b|dirty|脏/.test(question)
            ? 'dirty'
            : /\bsach\b|clean|干净/.test(question.replace(/danh sach/g, ''))
              ? 'clean'
              : null
      if (condition && row.condition !== condition) return false
      if (
        /phong (?:con )?trong|con trong|trong toi nay|co the dat|available|空房/.test(question) &&
        row.bookableTonight !== true
      )
        return false
    }
    if (key === 'reservations') {
      const status = /dang (?:o|luu tru)|in house|在住/.test(question)
        ? 'IN_HOUSE'
        : /da huy|cancelled|已取消/.test(question)
          ? 'CANCELLED'
          : null
      if (status && row.status !== status) return false
      if (
        /nhan phong hom nay|khach den hom nay/.test(question) &&
        (row.status !== 'CONFIRMED' || row.checkIn !== context.businessDate)
      )
        return false
      if (
        /tra phong hom nay|khach di hom nay/.test(question) &&
        (row.status !== 'IN_HOUSE' || row.checkOut !== context.businessDate)
      )
        return false
    }
    if (key === 'stock' && /sap het|duoi dinh muc|low stock/.test(question) && !row.lowStock)
      return false
    const haystack = normalizeQuestion(recordText(row, t))
    return tokens.every((token) => haystack.includes(token))
  })
  if (!matches.length) return workspaceClarification(text, context, scope, t, now)
  const title = t('chatbot.loadedRecords', {
    count: matches.length,
    group: t(`chatbot.group.${key}`),
  })
  const limit = 20
  const lines = matches.slice(0, limit).map((row) => recordText(row, t))
  if (matches.length > limit)
    lines.push(t('chatbot.moreRecords', { count: matches.length - limit }))
  return workspaceReply([title, ...lines].join('\n'), context)
}
