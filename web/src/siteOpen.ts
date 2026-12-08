// Whether the public API and the data dumps are switched on (switches.py),
// from /api/site, which App.vue reads on every page. Until it's read, both
// are taken as on, as the site was before there were switches.
import { reactive } from "vue";

export const siteOpen = reactive({ api: true, dumps: true });

export function adoptSite(site: { api?: boolean; dumps?: boolean } | null) {
  siteOpen.api = site?.api !== false;
  siteOpen.dumps = site?.dumps !== false;
}
