import { prefetchRoute as upstreamPrefetchRoute } from "@upstream/routes/prefetch.ts";
import { customRoutePrefetchers } from "@custom/registry/customRoutes";

export function prefetchRoute(path: string): void {
  const customLoad = customRoutePrefetchers[path];
  if (customLoad) {
    void customLoad();
    return;
  }
  upstreamPrefetchRoute(path);
}
