// Route: "/joining-kits": joining kit inspirations.
//
// A Server Component for the shell (hero, how-it-works, closing CTA). The
// filterable photo grid and its lightbox are client-side, in
// <JoiningKitsGallery>. The kits themselves are static data in
// src/lib/joining-kits-data.ts, photos in public/joining-kits/.
import type { Metadata } from "next";
import Link from "next/link";
import { Header } from "@/components/header";
import { Footer } from "@/components/footer";
import { Button } from "@/components/button";
import { Eyebrow } from "@/components/eyebrow";
import { JoiningKitsGallery } from "@/components/joining-kits/joining-kits-gallery";
import { joiningKits, kitInquiryHref } from "@/lib/joining-kits-data";
import sharedStyles from "@/styles/shared.module.css";
import styles from "@/styles/joining-kits.module.css";

export const metadata: Metadata = {
  title: "Employee Joining Kit Ideas",
  description:
    "Employee joining kit and onboarding kit ideas from real kits Handpikd has made: backpacks, bottles, diaries, apparel, tech add-ons and premium boxed sets, branded for your company.",
  alternates: { canonical: "/joining-kits" },
  openGraph: {
    title: "Employee Joining Kit Ideas | Handpikd",
    images: [{ url: `/joining-kits/${joiningKits[0].slug}.jpg` }],
  },
};

const STEPS = [
  {
    title: "Pick a starting point",
    text: "Choose a kit below, or tell us your budget per new joiner and we'll suggest one.",
  },
  {
    title: "Make it yours",
    text: "Swap items, choose colours and add your logo, a welcome note or each joiner's name.",
  },
  {
    title: "Delivered for every batch",
    text: "One-off or recurring: hire every month? Set up a 3, 6, 9 or 12 month plan for a fixed quantity.",
  },
];

export default function JoiningKitsPage() {
  return (
    <>
      <Header />
      <main className={sharedStyles.pageMain}>
        <div className={styles.hero}>
          <Eyebrow>Joining kits</Eyebrow>
          <h1 className={styles.heroTitle}>Joining kit inspirations</h1>
          <p className={styles.heroSubtitle}>
            Real onboarding kits we&apos;ve put together for companies, from everyday essentials to premium
            boxed sets. Find one you like and we&apos;ll make it in your brand.
          </p>
          <div className={styles.heroActions}>
            <Button href={kitInquiryHref()} variant="primary">
              Get a quote
            </Button>
            <Button href="/catalogue" variant="tertiary">
              Browse the catalogue
            </Button>
          </div>
        </div>

        <JoiningKitsGallery />

        <section className={styles.steps} aria-labelledby="how-it-works">
          <h2 id="how-it-works" className={styles.sectionTitle}>
            How it works
          </h2>
          <ol className={styles.stepList}>
            {STEPS.map((step, index) => (
              <li key={step.title} className={styles.step}>
                <span className={styles.stepNumber} aria-hidden="true">
                  {index + 1}
                </span>
                <h3 className={styles.stepTitle}>{step.title}</h3>
                <p className={styles.stepText}>{step.text}</p>
              </li>
            ))}
          </ol>
          <p className={styles.stepsNote}>
            Recurring joining kits can run on a fixed-quantity plan; see our{" "}
            <Link href="/policies/order-policy" className={styles.inlineLink}>
              ordering policy
            </Link>
            .
          </p>
        </section>

        <div className={styles.closingCta}>
          <h2 className={styles.sectionTitle}>Onboarding new people soon?</h2>
          <p className={styles.closingText}>
            Tell us how many joiners and your budget per kit. We&apos;ll come back with options and
            mock-ups in your branding.
          </p>
          <div className={styles.heroActions}>
            <Button href={kitInquiryHref()} variant="primary">
              Get a quote
            </Button>
            <Button href="/#connect" variant="tertiary">
              Talk to us
            </Button>
          </div>
        </div>
      </main>
      <Footer />
    </>
  );
}
