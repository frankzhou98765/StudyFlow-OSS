import { createRouter, createWebHistory } from 'vue-router';
import HomeView from './views/HomeView.vue';
import NotFoundView from './views/NotFoundView.vue';
import { bootstrap } from './workspaceApi';
const NotesEntryView = () => import('./views/NotesEntryView.vue');
const StudySetsView = () => import('./views/StudySetsView.vue');
const CalendarView = () => import('./views/CalendarView.vue');
const StudyWorkspaceView = () => import('./views/StudyWorkspaceView.vue');

export const router = createRouter({history:createWebHistory(),routes:[
  // Public account entries are rendered by AuthGate, outside the private workspace layout.
  ...['login','register','recover','account-action'].map(path=>({path:'/'+path,name:path,children:[],meta:{public:true}})),
  {path:'/',name:'home',component:HomeView,meta:{page:'home'}},
  {path:'/sets',name:'sets',component:StudySetsView,meta:{page:'sets'}},
  {path:'/calendar',name:'calendar',component:CalendarView,meta:{page:'calendar'}},
  {path:'/settings',name:'settings',component:HomeView,meta:{page:'settings'}},
  {path:'/admin',name:'admin',component:()=>import('./views/AdminView.vue'),meta:{page:'admin'}},
  {path:'/sets/:setId/plan',name:'study-plan',component:StudyWorkspaceView,meta:{page:'plan'}},
  {path:'/sets/:setId/daily',name:'study-daily',component:StudyWorkspaceView,meta:{page:'daily'}},
  {path:'/sets/:setId/chat',name:'study-chat',component:StudyWorkspaceView,meta:{page:'chat'}},
  {path:'/sets/:setId/requirements',name:'study-requirements',component:StudyWorkspaceView,meta:{page:'requirements'}},
  {path:'/sets/:setId/route',name:'study-route',component:StudyWorkspaceView,meta:{page:'route'}},
  {path:'/sets/:setId/stats',name:'study-stats',component:StudyWorkspaceView,meta:{page:'analytics'}},
  {path:'/notes',name:'notes-entry',component:NotesEntryView,meta:{page:'notes-entry'}},
  {path:'/sets/:setId/notes',name:'study-notes',component:StudyWorkspaceView,meta:{page:'notes'}},
  ...['today','plans','assistant','assistant/new','statistics','history'].map(path=>({path:'/'+path,component:HomeView,meta:{legacy:path}})),
  {path:'/:pathMatch(.*)*',name:'not-found',component:NotFoundView,meta:{page:'not-found'}},
]});
router.beforeEach(async to => {
  if(to.name==='study-plan'&&to.query.tool==='create'){
    const {tool,...query}=to.query;
    return {path:`/sets/${encodeURIComponent(String(to.params.setId))}/chat`,query,hash:to.hash,replace:true};
  }
  if(to.name==='study-plan'&&to.query.tool==='curriculum'){
    const {tool,...query}=to.query;
    return {path:to.path,query,hash:to.hash,replace:true};
  }
  if(to.name==='study-plan'&&to.query.tool==='adjust'){const {tool:_tool,...query}=to.query;return {path:to.path,query:{...query,adjust:'1'},replace:true};}
  if (!to.meta.legacy) return;
  try {
    const boot = await bootstrap();
    const id = boot.state?.goal.study_set_id;
    if (!id) return '/sets';
    const old = String(to.meta.legacy);
    const tools:Record<string,string> = {today:'overview','assistant/new':'create',history:'history'};
    return {path:`/sets/${encodeURIComponent(id)}/${old==='statistics'?'stats':'plan'}`,query:old==='assistant'?{adjust:'1'}:tools[old]?{tool:tools[old]}:{},replace:true};
  } catch { return {path:'/sets',replace:true}; }
});
