import { createRouter, createWebHashHistory } from 'vue-router'
import Workbench from '../views/local/workbench/Workbench.vue'
import LibraryPage from '../views/local/workbench/LibraryPage.vue'
import ExportPage from '../views/local/workbench/ExportPage.vue'
import AnswersPage from '../views/local/answers/AnswersPage.vue'
import PracticePage from '../views/local/practice/PracticePage.vue'
import SyncCenterPage from '../views/local/community/SyncCenterPage.vue'
import CommunityPatchesPage from '../views/local/community/CommunityPatchesPage.vue'
import LocalOverridePage from '../views/local/community/LocalOverridePage.vue'
import FeedbackPage from '../views/local/community/FeedbackPage.vue'
import SystemFeedbackPage from '../views/local/community/SystemFeedbackPage.vue'
import SubmissionsPage from '../views/local/community/SubmissionsPage.vue'
import SettingsPage from '../views/local/community/SettingsPage.vue'
import SpeakLabPage from '../views/local/speaklab/SpeakLabPage.vue'

export default createRouter({
  history: createWebHashHistory(),
  routes: [
    {
      path: '/',
      component: Workbench,
      children: [
        { path: '', name: 'library', component: LibraryPage },
        { path: 'export', name: 'export', component: ExportPage },
        { path: 'answers/:examId', name: 'answers', component: AnswersPage },
        { path: 'practice/:examId', name: 'practice', component: PracticePage },
        { path: 'sync', name: 'sync', component: SyncCenterPage },
        { path: 'patches', name: 'patches', component: CommunityPatchesPage },
        { path: 'override/:examId', name: 'override', component: LocalOverridePage },
        { path: 'feedback/:examId?', name: 'feedback', component: FeedbackPage },
        { path: 'system-feedback', name: 'system-feedback', component: SystemFeedbackPage },
        { path: 'submissions/:examId?', name: 'submissions', component: SubmissionsPage },
        { path: 'settings', name: 'settings', component: SettingsPage },
        { path: 'speaklab', name: 'speaklab', component: SpeakLabPage },
        { path: ':pathMatch(.*)*', redirect: { name: 'library' } },
      ],
    },
  ],
})
