import { readonly, ref } from 'vue'
import { resolveLocale, type UiLocale } from './locale'
const key = 'meshstrata.ui.v1'
function restore(): UiLocale | undefined { try { const v = localStorage.getItem(key); return v === 'en' || v === 'zh-CN' ? v : undefined } catch { return } }
const saved = restore()
const selected = ref<UiLocale>(resolveLocale(saved))
let explicit = saved !== undefined
export const uiLocale = readonly(selected)
export function setUILocale(value: UiLocale) { selected.value = value; explicit = true; try { localStorage.setItem(key,value) } catch { /* in-memory preference still works */ } }
export function adoptDemoLocale(value: unknown) { if (!explicit && (value === 'en' || value === 'zh-CN')) setUILocale(value) }
