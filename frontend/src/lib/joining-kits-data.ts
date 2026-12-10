// ---------------------------------------------------------------------------
// Joining kit inspirations: the /joining-kits page
// ---------------------------------------------------------------------------
// Onboarding kits Handpikd has put together for clients, shown with
// permission. Photos live in public/joining-kits/<slug>.jpg (resized to 1600px
// on the long edge, metadata stripped, new joiners' names, faces and ID cards
// blurred). A replaced photo needs a new file name: next/image caches by URL
// for 30 days (see next.config.ts).
//
// `width`/`height` are the files' real pixel sizes, so next/image can reserve
// the right space before the photo loads.

export type KitStyle = "tech" | "boxed" | "apparel" | "eco" | "wellness";

export const KIT_STYLES: { value: KitStyle; label: string; blurb: string }[] = [
  { value: "tech", label: "Tech add-ons", blurb: "Headphones, earbuds, chargers, laptop stands" },
  { value: "boxed", label: "Premium boxed", blurb: "Curated sets in a branded presentation box" },
  { value: "apparel", label: "Apparel", blurb: "Polos, hoodies, jackets and caps" },
  { value: "eco", label: "Eco-friendly", blurb: "Jute and canvas totes, reusable bottles" },
  { value: "wellness", label: "Wellness & treats", blurb: "Nutrition, snacks and little indulgences" },
];

export type JoiningKit = {
  slug: string;
  /** Who it was made for; empty when the photo doesn't say. */
  client: string;
  title: string;
  items: string[];
  styles: KitStyle[];
  width: number;
  height: number;
};

export const joiningKits: JoiningKit[] = [
  {
    slug: "tcs-ai-fridays",
    client: "TCS",
    title: "Tech-loaded starter kit",
    items: ["Swiss Military backpack", "boAt wireless headphones", "Sling bag", "Branded hoodie", "Foldable laptop stand", "3-in-1 wireless charging stand", "Certificate of achievement"],
    styles: ["tech", "apparel"],
    width: 1373,
    height: 1600,
  },
  {
    slug: "onemed-billing",
    client: "OneMed Billing",
    title: "Personalised presentation box",
    items: ["Magnetic gift box", "Name-printed insulated bottle", "Hardbound notebook", "Metal pen", "Keychain", "Card holder", "Personal welcome note"],
    styles: ["boxed"],
    width: 1072,
    height: 1600,
  },
  {
    slug: "healthkart",
    client: "HealthKart",
    title: "Wellness joining kit",
    items: ["Laptop backpack", "Insulated bottle", "Notebook and pen", "Protein snacks and muesli", "Peanut butter", "Vitamins and collagen", "Protein bars"],
    styles: ["wellness"],
    width: 1210,
    height: 1600,
  },
  {
    slug: "walker-chandiok",
    client: "Walker Chandiok & Co LLP",
    title: "Eco-conscious welcome set",
    items: ["Laptop bag", "Jute tote", "Insulated bottle", "Notebook", "Metal pen", "USB keychain", "Badge reel", "Welcome letter"],
    styles: ["eco"],
    width: 1600,
    height: 1279,
  },
  {
    slug: "infosys",
    client: "Infosys",
    title: "Desk-day welcome kit",
    items: ["Laptop backpack", "Printed sipper bottle", "Ceramic mug", "Desk cube", "Welcome box", "Postcards and notebook", "Pen"],
    styles: [],
    width: 1600,
    height: 1114,
  },
  {
    slug: "broadridge",
    client: "Broadridge",
    title: "Executive boxed set",
    items: ["Rigid gift box", "Leatherette diary", "Metal pen", "USB drive", "Cable organiser", "Insulated bottle", "Congratulations card"],
    styles: ["boxed"],
    width: 1100,
    height: 1600,
  },
  {
    slug: "growqr",
    client: "GrowQR",
    title: "Campus-to-corporate kit",
    items: ["Backpack", "Polo t-shirt", "Cap", "Bottle", "Notebook and pen", "Sticker sheet"],
    styles: ["apparel"],
    width: 1600,
    height: 1405,
  },
  {
    slug: "capgemini",
    client: "Capgemini",
    title: "Work-ready essentials",
    items: ["Laptop backpack", "Steel bottle", "Wireless headphones", "Welcome box", "Pen in a kraft box", "Notebook", "Lanyard"],
    styles: ["tech"],
    width: 1600,
    height: 1401,
  },
  {
    slug: "hexaware",
    client: "Hexaware",
    title: "Brand-colour boxed kit",
    items: ["Branded jacket", "Mug", "Notebook, keychain and bottle set", "Pen", "Laptop backpack", "Welcome card"],
    styles: ["boxed", "apparel"],
    width: 1600,
    height: 1071,
  },
  {
    slug: "physicswallah",
    client: "Physics Wallah",
    title: "Welcome kit with treats",
    items: ["Backpack", "Polo t-shirt", "Notebook and pen", "Sipper bottle", "Congratulations card", "Chocolates and cookies"],
    styles: ["apparel", "wellness"],
    width: 1212,
    height: 1600,
  },
  {
    slug: "fractal",
    client: "Fractal",
    title: "Tech starter kit",
    items: ["Laptop backpack", "Insulated bottle", "Wireless earbuds", "Notebook", "Welcome card"],
    styles: ["tech"],
    width: 1600,
    height: 1204,
  },
  {
    slug: "eternal",
    client: "Eternal",
    title: "Culture-first welcome box",
    items: ["Welcome box", "Backpack", "Bottle", "Notebook and pen", "Culture handbook"],
    styles: ["boxed"],
    width: 1200,
    height: 1600,
  },
  {
    slug: "avantor",
    client: "Avantor",
    title: "Boxed tech set",
    items: ["Gift box", "Notebook", "Power bank", "Insulated bottle", "Keychain", "Polo t-shirt", "Headset", "Mouse"],
    styles: ["boxed", "tech", "apparel"],
    width: 1552,
    height: 1600,
  },
  {
    slug: "hg-holdings",
    client: "HG Holdings",
    title: "Name-tagged desk kit",
    items: ["Tote with name tag", "Polo t-shirt", "Coffee tumbler", "Bottle", "Diary and pen", "Card holder", "Lanyard"],
    styles: ["apparel"],
    width: 1600,
    height: 1214,
  },
  {
    slug: "truhome-finance",
    client: "Truhome Finance",
    title: "Everyday carry kit",
    items: ["Wildcraft backpack", "Bottle", "Tumbler", "Notebook", "Card holder", "Keychain", "Lanyard"],
    styles: [],
    width: 1600,
    height: 1197,
  },
  {
    slug: "xolve",
    client: "Xolve",
    title: "Black-and-red welcome box",
    items: ["Welcome box", "Laptop backpack", "Insulated bottle", "Diary", "Mug with lid", "Welcome card"],
    styles: ["boxed"],
    width: 1600,
    height: 1199,
  },
  {
    slug: "sintex",
    client: "Sintex",
    title: "Audio and drinkware kit",
    items: ["boAt headphones", "Diary", "Bottle", "Pen", "Tumbler", "Branded pouch"],
    styles: ["tech"],
    width: 1600,
    height: 1338,
  },
  {
    slug: "tagged",
    client: "Tagged",
    title: "Jute tote starter",
    items: ["Jute tote", "Borosil bottle", "Laptop stand", "Badge reel", "Notebook", "Welcome cards"],
    styles: ["eco", "tech"],
    width: 1204,
    height: 1600,
  },
  {
    slug: "jwil",
    client: "JWIL",
    title: "Canvas tote kit",
    items: ["Canvas tote", "Backpack", "Polo t-shirt", "Steel bottle", "Spiral notebook and pen", "Lanyard", "Coaster"],
    styles: ["eco", "apparel"],
    width: 1600,
    height: 1192,
  },
  {
    slug: "ibm",
    client: "IBM",
    title: "Classic blue kit",
    items: ["Backpack", "Bottle", "Notebook", "Keychain", "Lanyard", "Photo frame", "Medallion", "Pen"],
    styles: [],
    width: 1600,
    height: 1099,
  },
  {
    slug: "reliance",
    client: "Reliance",
    title: "Polo and audio kit",
    items: ["Backpack", "Polo t-shirt", "Steel bottle", "boAt earbuds", "Welcome note"],
    styles: ["apparel", "tech"],
    width: 1600,
    height: 1186,
  },
  {
    slug: "acme",
    client: "ACME",
    title: "Boxed set with carry bag",
    items: ["Gift box with foam insert", "Notebook", "Bottle", "Pen", "Branded carry bag"],
    styles: ["boxed"],
    width: 1199,
    height: 1600,
  },
  {
    slug: "nephroplus",
    client: "NephroPlus",
    title: "Commuter kit",
    items: ["Laptop backpack", "Bottle", "Diary and pen", "Wireless earbuds", "Keychain"],
    styles: ["tech"],
    width: 1014,
    height: 1600,
  },
  {
    slug: "infosys-desk",
    client: "Infosys",
    title: "Desk setup kit",
    items: ["Laptop backpack", "Bottle", "Mug", "Desk cube", "Sticky notes set", "Desk mat", "Welcome box"],
    styles: [],
    width: 1600,
    height: 1025,
  },
  {
    slug: "oracle",
    client: "Oracle",
    title: "Desk tech kit",
    items: ["Wireless keyboard", "Notebook", "Bottle", "Wireless charger", "Welcome card"],
    styles: ["tech"],
    width: 1600,
    height: 1190,
  },
  {
    slug: "tcs-ai-fridays-flatlay",
    client: "TCS",
    title: "Tech-loaded starter kit, unpacked",
    items: ["Swiss Military backpack", "boAt headphones", "Sling bag", "Hoodie", "Laptop stand", "Wireless charging stand", "Certificate"],
    styles: ["tech", "apparel"],
    width: 1200,
    height: 1600,
  },
  {
    slug: "tech-desk-setup",
    client: "",
    title: "Day-one desk setup",
    items: ["Laptop backpack", "Insulated bottle", "Multi-device keyboard", "Wireless earbuds", "Notebook"],
    styles: ["tech"],
    width: 1600,
    height: 1008,
  },
];

// The quote button's link: it pre-fills the hamper inquiry's occasion.
export function kitInquiryHref(kit?: JoiningKit): string {
  const occasion = kit
    ? `Joining kit (like the ${kit.client ? `${kit.client} ` : ""}${kit.title.toLowerCase()})`
    : "Joining kit";
  return `/hamper-inquiry-form?occasion=${encodeURIComponent(occasion)}`;
}
