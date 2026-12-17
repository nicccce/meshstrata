import { useI18n } from 'vue-i18n'

const byteUnits = ['B', 'KiB', 'MiB', 'GiB', 'TiB'] as const

function formatUnit(value: number | string | null | undefined, units: readonly string[], suffix = '') {
  if (value === null || value === undefined || value === '') return undefined
  const num = typeof value === 'bigint' ? Number(value) : Number(value)
  if (!Number.isFinite(num) || num < 0) return undefined
  let scaled = num
  let idx = 0
  while (scaled >= 1024 && idx < units.length - 1) {
    scaled /= 1024
    idx++
  }
  return { scaled, unit: units[idx]! + suffix, idx }
}

export function useFormat() {
  const { locale, t } = useI18n()
  return {
    date(value?: string | null) {
      const d = value ? new Date(value) : undefined
      return d && Number.isFinite(d.getTime())
        ? new Intl.DateTimeFormat(locale.value, { dateStyle: 'medium', timeStyle: 'short' }).format(d)
        : t('common.unknown')
    },
    number(value?: number | null) {
      return value == null ? t('common.unknown') : new Intl.NumberFormat(locale.value).format(value)
    },
    bytes(value?: number | string | null) {
      if (value === null || value === undefined || value === '') return t('common.unknown')
      try {
        const big = typeof value === 'string' && /^\d+$/.test(value.trim()) ? BigInt(value.trim()) : undefined
        const num = big !== undefined ? Number(big) : Number(value)
        const parsed = formatUnit(num, byteUnits)
        if (!parsed) return t('common.unknown')
        const formatted = new Intl.NumberFormat(locale.value, {
          maximumFractionDigits: parsed.idx === 0 ? 0 : parsed.scaled >= 100 ? 1 : 2,
        }).format(parsed.scaled)
        return `${formatted} ${parsed.unit}`
      } catch {
        return t('common.unknown')
      }
    },
    rate(value?: number | null) {
      if (value === null || value === undefined || !Number.isFinite(value) || value < 0) return t('common.unknown')
      if (value > 0 && value < 1) {
        return `${new Intl.NumberFormat(locale.value, { maximumSignificantDigits: 2 }).format(value)} B/s`
      }
      const parsed = formatUnit(value, byteUnits, '/s')
      if (!parsed) return t('common.unknown')
      const formatted = new Intl.NumberFormat(locale.value, {
        maximumFractionDigits: parsed.idx === 0 ? 0 : parsed.scaled >= 100 ? 1 : 2,
      }).format(parsed.scaled)
      return `${formatted} ${parsed.unit}`
    },
  }
}
