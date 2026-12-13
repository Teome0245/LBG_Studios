import { createRouter, createWebHistory } from "vue-router";
import HomePage from "../pages/HomePage.vue";
import LyraPage from "../pages/LyraPage.vue";
import BrainConsciencePage from "../pages/BrainConsciencePage.vue";
import AgentsMapPage from "../pages/AgentsMapPage.vue";
import ProvidersCatalogPage from "../pages/ProvidersCatalogPage.vue";
import VisioPage from "../pages/VisioPage.vue";
import AgentsPage from "../pages/AgentsPage.vue";

const routes = [
  { path: "/", component: HomePage },
  { path: "/lyra", component: LyraPage },
  { path: "/brain", component: BrainConsciencePage },
  { path: "/agents/map", component: AgentsMapPage },
  { path: "/providers/catalog", component: ProvidersCatalogPage },
  { path: "/visio", component: VisioPage },
  { path: "/agents", component: AgentsPage }
];

export const router = createRouter({
  history: createWebHistory(),
  routes
});
