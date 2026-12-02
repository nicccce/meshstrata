// Isolated browser fixture entry; never imported by production code.
import { createApp, h, shallowRef } from 'vue'
import { createRouter, createWebHashHistory, RouterView } from 'vue-router'
import { appContextKey } from '../../../controller/web/src/app/context'
import { createLiveContext } from '../../../controller/web/src/data/context'
import { i18n } from '../../../controller/web/src/i18n'
import { setUILocale } from '../../../controller/web/src/preferences'
import Subscriptions from '../../../controller/web/src/features/subscriptions/SubscriptionsPage.vue'
import SubscriptionDetail from '../../../controller/web/src/features/subscriptions/SubscriptionDetailPage.vue'
import SubscriptionEditor from '../../../controller/web/src/features/subscriptions/SubscriptionEditorPage.vue'
import Profiles from '../../../controller/web/src/features/rule-profiles/RuleProfilesPage.vue'
import ProfileEditor from '../../../controller/web/src/features/rule-profiles/RuleProfileEditorPage.vue'
import Activity from '../../../controller/web/src/features/activity/ActivityPage.vue'
import Task from '../../../controller/web/src/features/activity/ReleaseDetailPage.vue'
import Overview from '../../../controller/web/src/features/overview/OverviewPage.vue'
const context=createLiveContext()
await context.session.login('fixture_admin','fixture-in-memory-password',new AbortController().signal)
await context.refreshCapabilities(new AbortController().signal)
const router=createRouter({history:createWebHashHistory(),routes:[
 {name:'overview',path:'/overview',component:Overview},
 {name:'subscriptions',path:'/subscriptions',component:Subscriptions},
 {name:'subscription-new',path:'/subscriptions/new',component:SubscriptionEditor},
 {name:'subscription-edit',path:'/subscriptions/:subscriptionId/edit',component:SubscriptionEditor},
 {name:'subscription-detail',path:'/subscriptions/:subscriptionId',component:SubscriptionDetail},
 {name:'rule-profiles',path:'/profiles',component:Profiles},
 {name:'profile-new',path:'/profiles/new',component:ProfileEditor},
 {name:'profile-edit',path:'/profiles/:profileId/edit',component:ProfileEditor},
 {name:'activity',path:'/activity',component:Activity},
 {name:'release-detail',path:'/tasks/:releaseId',component:Task},
 ...['nodes','routes','node-detail','route-detail'].map(name=>({name,path:`/sibling/${name}/:nodeId?/:routeId?`,component:{render:()=>h('p','Sibling integration remains gated')}})),
 {path:'/',redirect:'/overview'},
]})
const app=createApp({render:()=>h('main',[h('nav',[h('button',{id:'english',onClick:()=>setUILocale('en')},'English'),h('button',{id:'chinese',onClick:()=>setUILocale('zh-CN')},'中文')]),h(RouterView,{key:router.currentRoute.value.fullPath})])})
app.provide(appContextKey,shallowRef(context));app.use(router);app.use(i18n);await router.isReady();app.mount('#app')
