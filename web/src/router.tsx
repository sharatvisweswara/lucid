import {
  createRootRoute,
  createRoute,
  createRouter,
  Outlet,
} from "@tanstack/react-router";
import { AskPage } from "@/pages/AskPage";
import { EntitiesPage } from "@/pages/EntitiesPage";
import { EntityDetailPage } from "@/pages/EntityDetailPage";
import { GraphPage } from "@/pages/GraphPage";
import { InboxPage } from "@/pages/InboxPage";
import { LibraryPage } from "@/pages/LibraryPage";
import { QuarantinePage } from "@/pages/QuarantinePage";
import { SettingsPage } from "@/pages/SettingsPage";

const rootRoute = createRootRoute({
  component: () => <Outlet />,
});

const indexRoute = createRoute({
  getParentRoute: () => rootRoute,
  path: "/",
  component: InboxPage,
});

const askRoute = createRoute({
  getParentRoute: () => rootRoute,
  path: "/ask",
  component: AskPage,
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

const settingsRoute = createRoute({
  getParentRoute: () => rootRoute,
  path: "/settings",
  component: SettingsPage,
});

const quarantineRoute = createRoute({
  getParentRoute: () => rootRoute,
  path: "/quarantine",
  component: QuarantinePage,
});

const routeTree = rootRoute.addChildren([
  indexRoute,
  askRoute,
  libraryRoute,
  entitiesRoute,
  graphAliasRoute,
  entityDetailRoute,
  graphRoute,
  settingsRoute,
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
