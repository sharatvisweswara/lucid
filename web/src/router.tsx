import { createRootRoute, createRoute, createRouter, redirect } from "@tanstack/react-router";
import { RootRoute } from "@/RootRoute";
import { IntelligencePage } from "@/pages/IntelligencePage";
import { EntitiesPage } from "@/pages/EntitiesPage";
import { EntityDetailPage } from "@/pages/EntityDetailPage";
import { GraphPage } from "@/pages/GraphPage";
import { InboxPage } from "@/pages/InboxPage";
import { LibraryPage } from "@/pages/LibraryPage";
import { QuarantinePage } from "@/pages/QuarantinePage";
import { SuggestionsPage } from "@/pages/SuggestionsPage";
import { ActivityPage } from "@/pages/ActivityPage";
import { SettingsPage } from "@/pages/SettingsPage";

const rootRoute = createRootRoute({
  component: RootRoute,
});

const indexRoute = createRoute({
  getParentRoute: () => rootRoute,
  path: "/",
  component: InboxPage,
});

const intelligenceRoute = createRoute({
  getParentRoute: () => rootRoute,
  path: "/intelligence",
  component: IntelligencePage,
});

// Backwards-compatible alias for the former Ask page.
const askRedirectRoute = createRoute({
  getParentRoute: () => rootRoute,
  path: "/ask",
  beforeLoad: ({ search }) => {
    throw redirect({ to: "/intelligence", search });
  },
});

const libraryRoute = createRoute({
  getParentRoute: () => rootRoute,
  path: "/library",
  component: LibraryPage,
});

const entitiesRoute = createRoute({
  getParentRoute: () => rootRoute,
  path: "/entities",
  component: EntitiesPage,
});

const graphAliasRoute = createRoute({
  getParentRoute: () => rootRoute,
  path: "/graph",
  component: EntitiesPage,
});

const entityDetailRoute = createRoute({
  getParentRoute: () => rootRoute,
  path: "/entities/$entityId",
  component: EntityDetailPage,
});

const graphRoute = createRoute({
  getParentRoute: () => rootRoute,
  path: "/graph-viz",
  component: GraphPage,
});

const suggestionsRoute = createRoute({
  getParentRoute: () => rootRoute,
  path: "/suggestions",
  component: SuggestionsPage,
});

const settingsRoute = createRoute({
  getParentRoute: () => rootRoute,
  path: "/settings",
  component: SettingsPage,
});

const activityRoute = createRoute({
  getParentRoute: () => rootRoute,
  path: "/activity",
  component: ActivityPage,
});

const quarantineRoute = createRoute({
  getParentRoute: () => rootRoute,
  path: "/quarantine",
  component: QuarantinePage,
});

const routeTree = rootRoute.addChildren([
  indexRoute,
  intelligenceRoute,
  askRedirectRoute,
  libraryRoute,
  entitiesRoute,
  graphAliasRoute,
  entityDetailRoute,
  graphRoute,
  suggestionsRoute,
  settingsRoute,
  activityRoute,
  quarantineRoute,
]);

export const router = createRouter({
  routeTree,
  defaultPreload: "intent",
});

declare module "@tanstack/react-router" {
  interface Register {
    router: typeof router;
  }
}
