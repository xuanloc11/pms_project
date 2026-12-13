import { useState, useRef } from 'react'
import { X } from 'lucide-react'
import LegacyOverlay from '../../components/LegacyOverlay.jsx'
import { decimalInput } from '../../../../shared/lib/number.js'
import './MatrixRatePricing.css'

export default function RoomRatePlanEditor({ rooms, plans, onClose, onSave }) {
  const initial = {
    roomTypeId: rooms[0]?.id || '',
    name: 'Giá khách sạn',
    channel: 'Direct',
    price: rooms[0]?.price || '',
    remoteRatePlanId: '',
  }
  const [form, setForm] = useState(initial),
    [busy, setBusy] = useState(false),
    [error, setError] = useState('')
  const working = useRef(false)
  const update = (patch) => setForm((old) => ({ ...old, ...patch }))
  async function save(event) {
    event.preventDefault()
    if (working.current) return
    try {
      const price = decimalInput(form.price, { min: '0.0001' })
      working.current = true
      setBusy(true)
      setError('')
      await onSave({ ...form, price })
      setForm(initial)
    } catch (failure) {
      setError(failure.message)
    } finally {
      working.current = false
      setBusy(false)
    }
  }
  return (
    <LegacyOverlay
      modal
      title="Quản lý rate plan"
      onClose={() => {
        if (!working.current) onClose()
      }}
      style={{
        position: 'fixed',
        inset: 0,
        display: 'flex',
        alignItems: 'center',
        justifyContent: 'center',
        padding: 12,
        zIndex: 120,
        background: 'rgba(9,24,40,.55)',
      }}
    >
      <section className="matrix-quick-dialog">
        <header className="matrix-pricing-header">
          <h2>Rate plan theo loại phòng</h2>
          <button
            type="button"
            disabled={busy}
            aria-label="Đóng quản lý rate plan"
            onClick={onClose}
          >
            <X size={18} />
          </button>
        </header>
        <form onSubmit={save}>
          <div className="matrix-pricing-body">
            <fieldset disabled={busy}>
              <label>
                Loại phòng
                <select
                  aria-label="Loại phòng của gói"
                  disabled={Boolean(form.id)}
                  value={form.roomTypeId}
                  onChange={(event) => update({ roomTypeId: event.target.value })}
                >
                  {rooms.map((room) => (
                    <option value={room.id} key={room.id}>
                      {room.name}
                    </option>
                  ))}
                </select>
              </label>
              <label>
                Kênh bán
                <select
                  value={form.channel}
                  onChange={(event) =>
                    update({
                      channel: event.target.value,
                      name:
                        event.target.value === 'Direct'
                          ? 'Giá khách sạn'
                          : `Rate ${event.target.value}`,
                      ...(event.target.value === 'Direct' ? { remoteRatePlanId: '' } : {}),
                    })
                  }
                >
                  {['Direct', 'Booking.com', 'Agoda', 'Ctrip', 'Expedia', 'Traveloka'].map(
                    (name) => (
                      <option key={name} value={name}>
                        {name === 'Direct' ? 'Khách sạn · Đặt trực tiếp' : name}
                      </option>
                    ),
                  )}
                </select>
              </label>
              <label>
                Tên gói giá
                <input
                  required
                  maxLength={120}
                  aria-label="Tên rate plan"
                  value={form.name}
                  onChange={(event) => update({ name: event.target.value })}
                />
              </label>
              <label>
                Giá mặc định / đêm
                <input
                  required
                  aria-label="Giá mặc định rate plan"
                  inputMode="decimal"
                  value={form.price}
                  onChange={(event) => update({ price: event.target.value })}
                />
              </label>
              {form.channel !== 'Direct' && (
                <label>
                  Rate Plan ID Channex (tùy chọn)
                  <input
                    value={form.remoteRatePlanId || ''}
                    readOnly={Boolean(form.id && form.remoteRatePlanId)}
                    onChange={(event) => update({ remoteRatePlanId: event.target.value.trim() })}
                  />
                </label>
              )}
              <p>
                Giá trực tiếp mặc định (Walk-in) dùng khi không chọn gói. Gói khách sạn áp dụng cho
                đặt phòng trực tiếp; mỗi gói có lịch giá riêng và dùng chung tồn phòng.
              </p>
              <div className="matrix-quick-plan-list">
                {plans.map((plan) => (
                  <div className="matrix-quick-plan-group" key={plan.id}>
                    <button
                      type="button"
                      onClick={() =>
                        setForm({
                          id: plan.id,
                          roomTypeId: plan.roomTypeId,
                          name: plan.name,
                          channel: plan.channel === 'Hotel' ? 'Direct' : plan.channel,
                          price: plan.price,
                          remoteRatePlanId: plan.remoteRatePlanId || '',
                        })
                      }
                    >
                      {rooms.find((room) => room.id === plan.roomTypeId)?.name} · {plan.name} ·{' '}
                      {['Direct', 'Hotel'].includes(plan.channel)
                        ? 'Đặt trực tiếp'
                        : plan.remoteRatePlanId
                          ? 'Đã liên kết'
                          : 'Chưa liên kết OTA'}
                    </button>
                  </div>
                ))}
              </div>
            </fieldset>
            {error && (
              <p className="matrix-pricing-error" role="alert">
                {error}
              </p>
            )}
          </div>
          <footer className="matrix-pricing-footer">
            <button type="button" disabled={busy} onClick={() => setForm(initial)}>
              Thêm gói mới
            </button>
            <button type="submit" className="primary" disabled={busy}>
              {busy ? 'Đang lưu…' : 'Lưu rate plan'}
            </button>
            <button type="button" disabled={busy} onClick={onClose}>
              Đóng
            </button>
          </footer>
        </form>
      </section>
    </LegacyOverlay>
  )
}
