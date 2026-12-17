;(() => {
  const byId = (id) => document.getElementById('dm-' + id)
  const panel = byId('panel'),
    launch = byId('launch'),
    log = byId('log')
  const chat = byId('chat'),
    dates = byId('dates'),
    field = chat.querySelector('input')
  const { arrival, departure, guests, budget } = dates.elements
  const money = (n) => n.toLocaleString('vi-VN') + ' ₫'
  const iso = (date) => date.toISOString().slice(0, 10)
  const today = new Intl.DateTimeFormat('sv-SE', { timeZone: 'Asia/Ho_Chi_Minh' }).format(
    new Date(),
  )
  const plus = (day, n) => iso(new Date(Date.parse(day) + 86400000 * n))
  const fmt = (day) => day.split('-').reverse().join('/')
  const copy = (id) => document.getElementById(id)?.querySelector('.body-copy')?.textContent?.trim()
  const normalize = (text) =>
    text
      .toLowerCase()
      .normalize('NFD')
      .replace(/[\u0300-\u036f]/g, '')
      .replaceAll('đ', 'd')
  const rooms = [...document.querySelectorAll('section[id^="rooms-"]')].map((el) => ({
    name: el.querySelector('h2').textContent,
    body: copy(el.id),
    id: el.id,
  }))
  let busy = false,
    totalBudget = false
  function say(text, mine = false) {
    const p = document.createElement('p')
    if (mine) p.className = 'mine'
    p.textContent = text
    log.append(p)
    log.scrollTop = log.scrollHeight
    return p
  }
  function link(id, label) {
    if (!document.getElementById(id)) return
    const a = document.createElement('a')
    a.href = '#' + id
    a.textContent = label + ' →'
    a.onclick = () => toggle(false)
    log.append(a)
    log.scrollTop = log.scrollHeight
  }
  function toggle(open) {
    panel.hidden = !open
    launch.hidden = open
    launch.setAttribute('aria-expanded', String(open))
    ;(open ? panel.querySelector('.bar button') : launch).focus({ preventScroll: true })
  }
  launch.onclick = () => toggle(true)
  panel.querySelector('.bar button').onclick = () => toggle(false)
  panel.onkeydown = (e) => {
    if (e.key === 'Escape') toggle(false)
  }
  function showDates(show = true) {
    dates.hidden = !show
    panel.querySelector('.chips').hidden = show
    log.scrollTop = log.scrollHeight
  }
  dates.querySelector('button').onclick = () => showDates(false)
  arrival.min = today
  arrival.max = plus(today, 365)
  arrival.onchange = () => {
    if (!arrival.value) return
    departure.min = plus(arrival.value, 1)
    departure.max = plus(arrival.value, 30)
    if (departure.value < departure.min || departure.value > departure.max)
      departure.value = departure.min
  }
  budget.oninput = () => {
    totalBudget = false
  }
  function booking() {
    say(
      'Bạn có thể đặt trực tiếp với lễ tân Dốc Mận. Cho lễ tân biết ngày đến, ngày đi, số khách và hạng phòng bạn thích nhé. Phòng chỉ được giữ khi lễ tân xác nhận.\n\nHotline 0263 000 1818\nEmail datphong@docman.example.com\nĐây là thông tin mẫu của bản demo. Vui lòng không chuyển khoản.',
    )
  }
  async function lookup() {
    if (busy) return
    const start = arrival.value,
      end = departure.value,
      people = Number(guests.value)
    const nights = (Date.parse(end) - Date.parse(start)) / 86400000
    if (!start || !end || start < today || start > arrival.max || nights < 1 || nights > 30) {
      say(
        'Bạn chọn lại ngày nhé. Mình tra được từ 1 đến 30 đêm, nhận phòng trong vòng một năm tới.',
      )
      showDates()
      return
    }
    const limit = Number(budget.value) * (totalBudget ? 1 : nights)
    busy = true
    showDates(false)
    const wait = say('Mình đang kiểm tra phòng trống…')
    try {
      const query = new URLSearchParams({ concierge: 'offers', arrival: start, departure: end })
      const res = await fetch(location.pathname + '?' + query, {
        credentials: 'omit',
        cache: 'no-store',
        signal: AbortSignal.timeout(20000),
      })
      if (res.status === 429) {
        say('Có nhiều lượt tra giá cùng lúc. Bạn thử lại sau một phút nhé.')
        return
      }
      if (!res.ok) throw Error()
      const { offers } = await res.json()
      const options = offers.filter((o) => o.capacity >= people)
      const fits = options.filter((o) => !limit || o.total <= limit)
      if (!options.length) {
        say(
          'Mình chưa tìm thấy phòng trống cho ' +
            people +
            ' khách trong cả kỳ này. Bạn thử đổi ngày hoặc hỏi lễ tân về phương án chia phòng nhé.',
        )
      } else {
        const lines = (fits.length ? fits : options.slice(0, 1)).map(
          (o) =>
            o.name +
            ' · ' +
            money(o.total) +
            (o.discount ? ' (đã giảm ' + money(o.discount) + ')' : ''),
        )
        say(
          fmt(start) +
            ' – ' +
            fmt(end) +
            '\n' +
            people +
            ' khách · Tổng cho 1 phòng, ' +
            nights +
            ' đêm\n\n' +
            (!fits.length ? 'Chưa có phòng trong ngân sách. Phòng gần nhất về giá là\n' : '') +
            lines.join('\n') +
            '\n\nGiá tại thời điểm tra cứu. Bạn chưa giữ phòng.',
        )
      }
      for (const [label, action] of [
        ['Đổi ngày', () => showDates()],
        ['Cách đặt phòng', booking],
      ]) {
        const button = document.createElement('button')
        button.textContent = label
        button.onclick = action
        log.append(button)
      }
    } catch {
      say(
        'Mình chưa kết nối được với hệ thống phòng. Bạn thử lại hoặc chọn Đặt phòng để liên hệ lễ tân nhé.',
      )
    } finally {
      wait.remove()
      busy = false
      log.scrollTop = log.scrollHeight
    }
  }
  dates.onsubmit = (e) => {
    e.preventDefault()
    say(
      fmt(arrival.value) +
        ' – ' +
        fmt(departure.value) +
        ', ' +
        guests.value +
        ' khách' +
        (budget.value ? ', ' + money(+budget.value) + '/đêm' : ''),
      true,
    )
    totalBudget = false
    lookup()
  }
  function answer(raw) {
    if (!raw.trim() || busy) return
    say(raw, true)
    showDates(false)
    const q = normalize(raw)
    const count = q.match(/\b(\d{1,2})\s*(?:nguoi|khach|nguoi lon|ban)\b/)
    if (count && (+count[1] > 4 || !+count[1])) {
      say(
        'Mỗi phòng ở Dốc Mận đón tối đa 4 khách. Lễ tân có thể giúp bạn xếp nhiều phòng cho cả nhóm.',
      )
      booking()
      return
    }
    if (count) guests.value = String(+count[1])
    const amount =
      q.match(/\b(\d+(?:[.,]\d+)?)\s*(trieu|tr|k|nghin|ngan)\b/) ||
      q.match(/\b(\d{1,3}(?:[.,]\d{3})+|\d{5,9})\s*(?:d|vnd|₫)?\b/)
    if (amount) {
      budget.value = String(
        Math.round(
          amount[2]
            ? Number(amount[1].replace(',', '.')) * (amount[2].startsWith('tr') ? 1e6 : 1000)
            : Number(amount[1].replace(/[.,]/g, '')),
        ),
      )
      totalBudget = /tong|ca ky|ca chuyen|cho \d+ dem/.test(q)
    }
    const days = [...q.matchAll(/\b(\d{1,2})[\/-](\d{1,2})(?:[\/-](\d{4}|\d{2})(?!\/))?\b/g)]
    const duration = q.match(/\b(\d+)\s*dem/)
    if (days.length || /hom nay|ngay mai|toi nay/.test(q)) {
      const parsed = days.map(([, d, m, y]) => {
        const suffix = '-' + m.padStart(2, '0') + '-' + d.padStart(2, '0')
        let year = y ? (y.length === 2 ? '20' + y : y) : today.slice(0, 4)
        if (!y && year + suffix < today) year = String(+year + 1)
        const value = year + suffix
        return Number.isFinite(Date.parse(value)) && iso(new Date(value)) === value ? value : null
      })
      if (parsed.includes(null)) {
        say('Ngày này chưa hợp lệ. Bạn chọn lại trên lịch giúp mình nhé.')
        showDates()
        return
      }
      if (duration && (+duration[1] < 1 || +duration[1] > 30)) {
        say('Bạn chọn kỳ nghỉ từ 1 đến 30 đêm nhé.')
        showDates()
        return
      }
      arrival.value = parsed[0] || plus(today, q.includes('ngay mai') ? 1 : 0)
      departure.value =
        parsed[1] || (duration && +duration[1] <= 30 ? plus(arrival.value, +duration[1]) : '')
      if (departure.value) return lookup()
      arrival.onchange()
      say('Bạn xác nhận ngày trả phòng và số khách bên dưới nhé.')
      showDates()
      return
    }
    if (/huy phong|hoan tien|coc|thu cung|cho meo|an sang|do xe|dau xe|bai xe|phu thu/.test(q)) {
      say('Mục này cần lễ tân xác nhận thêm để mình không báo nhầm cho bạn.')
      booking()
      return
    }
    if (/nhan phong|tra phong|check.?in|check.?out|den som|ve muon|may gio/.test(q))
      return say(copy('faq-main'))
    if (
      /tien ich|wifi|wi-fi|hanh ly|gui do|nuoc nong|may say|phong tam|dich vu|giat|xe may|minibar/.test(
        q,
      )
    )
      return say(
        copy('amenities-main') +
          '\n\nBạn cũng có thể hỏi lễ tân về giặt ủi, thuê xe máy và minibar. Phí dịch vụ tính riêng.',
      )
    if (/uu dai|khuyen mai|giam gia|voucher|giua tuan/.test(q)) {
      say(copy('offers-main'))
      return
    }
    if (/dia chi|duong di|ban do|o dau|vi tri|taxi/.test(q)) {
      say(copy('contact-main'))
      link('contact-main', 'Xem đường đi')
      return
    }
    if (/dat phong|lien he|hotline|email|dien thoai|giu phong|so dt/.test(q)) return booking()
    if (/con phong|phong trong|kiem tra|tra gia|xem gia/.test(q)) {
      say('Mình kiểm tra phòng cho ngày nào nhỉ?')
      showDates()
      return
    }
    if (amount || count || /phong|giuong|gia dinh|bao nhieu|gia|tu van|cap doi/.test(q)) {
      const family = +guests.value > 2 || /gia dinh/.test(q)
      if (family && +guests.value < 3 && !count) guests.value = '4'
      const wanted = family
        ? /gia dinh/
        : /twin|rieng|hai giuong|2 giuong/.test(q)
          ? /hai giuong/
          : /phong doi|cap doi/.test(q)
            ? /doi/
            : /./
      const suitable = rooms.filter((r) => wanted.test(normalize(r.name)))
      const fits = suitable.filter(
        (r) =>
          !budget.value ||
          totalBudget ||
          Number(r.body?.split('₫')[0].replace(/\D/g, '')) <= +budget.value,
      )
      say(
        (fits.length
          ? 'Giá tham khảo mỗi đêm'
          : 'Giá niêm yết cao hơn ngân sách. Bạn thử kiểm tra ngày có ưu đãi nhé.') +
          '\n' +
          (fits.length ? fits : suitable)
            .map((r) => r.name + ' · ' + r.body?.split('\n')[0])
            .join('\n'),
      )
      if (fits.length === 1) {
        say(fits[0].body.split('\n').slice(1).join('\n').trim())
        link(fits[0].id, 'Xem hình phòng')
      }
      showDates()
      return
    }
    say(
      'Mình có thể giúp bạn chọn phòng, xem giá, giờ nhận trả phòng hoặc chỉ đường. Bạn thử hỏi “2 người từ 04/01/2027 đến 06/01/2027 còn phòng không?” nhé.',
    )
  }
  panel.querySelectorAll('.chips button').forEach((b) => (b.onclick = () => answer(b.textContent)))
  chat.onsubmit = (e) => {
    e.preventDefault()
    if (!busy) {
      answer(field.value)
      field.value = ''
    }
  }
})()
