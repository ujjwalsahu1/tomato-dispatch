// Line drawings share a single stroke weight at menu and navigation sizes.
const paths = {
  pin:'<path d="M20 10c0 6-8 12-8 12S4 16 4 10a8 8 0 1 1 16 0Z"/><circle cx="12" cy="10" r="2.75"/>',
  down:'<path d="m6 9 6 6 6-6"/>', arrow:'<path d="M12 4v16M5 13l7 7 7-7"/>',
  next:'<path d="M4 12h16m-7-7 7 7-7 7"/>',
  user:'<circle cx="12" cy="12" r="9.7"/><circle cx="12" cy="9" r="3"/><path d="M5.5 19c3-5.5 10-5.5 13 0"/>',
  bag:'<path d="M4 7h16l1 14H3L4 7Zm4 2V6a4 4 0 1 1 8 0v3"/>',
  heart:'<path d="M12 21C5 16 2 12.5 2 8.5c0-5 6-7 10-2.5 4-4.5 10-2.5 10 2.5 0 4-3 7.5-10 12.5Z"/>',
  search:'<circle cx="10" cy="10" r="7.2"/><path d="m15.5 15.5 5.5 5.5"/>',
  all:'<rect x="3" y="3" width="7" height="7" rx="2"/><rect x="14" y="3" width="7" height="7" rx="2"/><rect x="3" y="14" width="7" height="7" rx="2"/><rect x="14" y="14" width="7" height="7" rx="2"/>',
  meal:'<path d="M2 18h20M5 21h14M3 15a9 9 0 1 1 18 0ZM12 6V3M10 3h4M7 12l2-2"/>',
  snack:'<path d="M2 18 10.5 4Q12 2 13.5 4L22 18q1 2-2 2H4q-3 0-2-2Z"/><path d="m7 18 4-4-2-2 4-4-1-4m3 11 1 .5"/>',
  sweet:'<path d="M3 12q0 7 8 9h2q8-2 8-9H3Zm3 7-1 2m13-2 1 2M3 12a4 4 0 0 1 7-4m4 0a4 4 0 0 1 7 4M8 7a4 4 0 0 1 8 0m-8 5a4 4 0 0 1 8 0"/>',
  tea:'<path d="M3 9h14v4a7 7 0 0 1-14 0Zm14 1h2a3 3 0 0 1 0 6h-2M3 21h15M7 6c-2-2 2-2 0-4m5 4c-2-2 2-2 0-4"/>',
  help:'<path d="M5 18.5 2 22l.8-6C-1 8 5 2 12 2c6 0 10 4 10 9.5S18 21 12 21c-3 0-5-.5-7-2.5Z"/><circle cx="8" cy="12" r=".55"/><circle cx="12" cy="12" r=".55"/><circle cx="16" cy="12" r=".55"/>',
  spark:'<path d="m12 2 2.6 7.4L22 12l-7.4 2.6L12 22l-2.6-7.4L2 12l7.4-2.6Z"/>',
  add:'<path d="M5 12h14M12 5v14"/>',minus:'<path d="M5 12h14"/>',close:'<path d="M5 5l14 14M19 5 5 19"/>',
  check:'<path d="m4 12 5 5L20 6"/>', send:'<path d="m2 2 20 10-20 10 4-10Zm4 10h16"/>',
  clock:'<circle cx="12" cy="12" r="9.5"/><path d="M12 6v6l4 2"/>',
  rider:'<circle cx="5" cy="17" r="3"/><circle cx="19" cy="17" r="3"/><path d="M5 17h8l4-9 2 9M3 12h6l4 5m4-9-1-4h-4M3 5h6v5H3Z"/>',
  home:'<path d="m2 10 10-8 10 8M5 9v12h14V9M9 21v-7h6v7"/>',
  admin:'<path d="M3 4v17h18M8 16v-4m5 4V5m5 11V9"/>',
  receipt:'<path d="M5 2h14v20l-4-2-3 2-3-2-4 2ZM9 7h6m-6 5h6"/>',
  kitchen:'<path d="M5 13c-5-1-4-8 2-8a5.5 5.5 0 0 1 10 0c6 0 7 7 2 8v8H5Zm0 4h14M12 13V9"/>'
};
export function icon(key,size=20) {
  return `<svg aria-hidden="true" width="${size}" height="${size}" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round">${paths[key]||''}</svg>`;
}
export const flower=`<svg width="46" height="25" viewBox="0 0 60 30" aria-hidden="true" fill="none" stroke="currentColor" stroke-width="1.35"><path d="M1 16h16q6-1 6-6c-1-5-9-4-7 2q1 2 3 0M59 16H43q-6-1-6-6c1-5 9-4 7 2q-1 2-3 0"/><path d="M30 3c7 8 5 9 0 17-5-8-7-9 0-17Zm0 17q-3-10-10-5 1 5 10 5 9 0 10-5-7-5-10 5Z"/><path d="M26 24h8M30 25v2M8 12v-1m44 1v-1"/></svg>`;
