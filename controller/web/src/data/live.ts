import type { DataAccess } from './contracts'
import type { ApiClient } from './http'
import * as D from './decoder'
import { listPath, resourcePath } from './paths'
import { validateMutation } from './mutation'
import { argument } from './errors'
export { APIError } from './errors'
// One client per live context. CSRF always comes from its current memory session.
export function createLiveData(api: ApiClient): DataAccess {
  return {
    mode: 'live',
    listNodes(query, signal) { return api.request({ method: 'GET', path: listPath('nodes',query), signal, decode: D.page(D.node) }) },
    getNode(id, signal) { return api.request({ method: 'GET', path: resourcePath('nodes',id), signal, decode: D.node }) },
    renameNode(id, name, mutation, signal) {
      validateMutation(mutation, 'edit')
      if (!name.trim() || name.length > 128) return argument()
      return api.request({ method: 'PATCH', path: resourcePath('nodes',id), signal, body: { ...mutation, name }, decode: D.node })
    },
    getTask(id, signal) { return api.request({ method: 'GET', path: resourcePath('tasks',id), signal, decode: D.task }) },
  }
}
