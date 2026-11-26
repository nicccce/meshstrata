import { createDemoContext } from '../data/context'
import { watch } from 'vue'
import { adoptDemoLocale, setUILocale } from '../preferences'
import { workspace, commands, resetEpoch } from '../demo/workspace'
export function createWorkspaceContext() {
  adoptDemoLocale(workspace.settings.locale)
  const stopLocale = watch(() => workspace.settings.locale, locale => { if (locale === 'en' || locale === 'zh-CN') setUILocale(locale) })
  const context = createDemoContext({
    epoch: resetEpoch,
    load: id => { const d = workspace.drafts.find(d => d.id === id); return d ? JSON.parse(JSON.stringify(d)) : undefined },
    save: draft => commands.saveDraft(draft),
    remove: id => commands.remove('drafts',id),
  })
  return Object.freeze({ ...context, dispose() { stopLocale(); context.dispose() } })
}
