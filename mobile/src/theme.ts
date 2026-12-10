// Same palette as backend/app/static/css/app.css so web and app look like one product.
export const colors = {
  ink: "#0b1530",
  sky: "#0096b8",
  sky2: "#00c2e0",
  sun: "#ffc83d",
  bg: "#f4f6fb",
  card: "#ffffff",
  line: "#e2e7f1",
  text: "#121a2e",
  muted: "#5f6b85",
  green: "#12a36b",
  amber: "#e09400",
  violet: "#6c55f5",
  gray: "#8792a8",
};

export const matchColor = {
  full: colors.green,
  aggregate: colors.violet,
  partial: colors.amber,
  undetermined: colors.gray,
} as const;

export const matchLabel = {
  full: "Полное совпадение",
  aggregate: "Совокупная партия",
  partial: "Частичное совпадение",
  undetermined: "Неопределённое",
} as const;

export const hsl = (h: number, l = 52) => `hsl(${h}, 70%, ${l}%)`;
