// Categorical palette checked for colour-blind readers; one set per surface, not an
// automatic inversion. A category keeps its colour whatever its rank in a period.
const LIGHT = ['#257de0', '#f47230', '#00b894', '#f2a600', '#ee7fac', '#008a17', '#6a4ce2', '#ec4647']
const DARK = ['#338ced', '#e76624', '#00a888', '#d28e05', '#e24d8b', '#0aac23', '#9887ef', '#eb6263']

export const chartTheme = (dark: boolean) => ({
  series: dark ? DARK : LIGHT,
  none: dark ? '#6b6b6b' : '#b3b3b3', // no category yet, or beyond the eighth
  previous: dark ? '#4a4a4a' : '#d9d9d9',
  text: dark ? '#efefef' : '#191919',
  muted: dark ? '#9c9c9c' : '#666666',
  grid: dark ? '#2e2e2e' : '#ececec',
  surface: dark ? '#171717' : '#ffffff',
})
