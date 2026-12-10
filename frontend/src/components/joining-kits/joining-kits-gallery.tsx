"use client";

// ---------------------------------------------------------------------------
// <JoiningKitsGallery>: the photo grid on /joining-kits
// ---------------------------------------------------------------------------
// Style filters (Tech add-ons, Premium boxed, ...), a masonry grid of kit
// cards, and a full-size viewer that steps through the filtered kits with the
// arrow buttons or ←/→ keys and closes on Escape or a backdrop click.
import { useCallback, useEffect, useMemo, useState } from "react";
import Image from "next/image";
import Link from "next/link";
import { ArrowRightIcon, ChevronRightIcon, XMarkIcon } from "@/components/icons";
import { KIT_STYLES, joiningKits, kitInquiryHref, type JoiningKit, type KitStyle } from "@/lib/joining-kits-data";
import styles from "@/styles/joining-kits.module.css";

function photo(kit: JoiningKit): string {
  return `/joining-kits/${kit.slug}.jpg`;
}

function altText(kit: JoiningKit): string {
  return `${kit.title}${kit.client ? ` made for ${kit.client}` : ""}: ${kit.items.join(", ")}`;
}

export function JoiningKitsGallery() {
  const [filter, setFilter] = useState<KitStyle | "all">("all");
  const [openIndex, setOpenIndex] = useState<number | null>(null);

  const shown = useMemo(
    () => (filter === "all" ? joiningKits : joiningKits.filter((kit) => kit.styles.includes(filter))),
    [filter],
  );

  const counts = useMemo(() => {
    const result = new Map<KitStyle, number>();
    for (const kit of joiningKits) for (const style of kit.styles) result.set(style, (result.get(style) ?? 0) + 1);
    return result;
  }, []);

  const close = useCallback(() => setOpenIndex(null), []);
  const step = useCallback(
    (by: number) => setOpenIndex((index) => (index === null ? null : (index + by + shown.length) % shown.length)),
    [shown.length],
  );

  return (
    <section className={styles.gallery} aria-label="Joining kits">
      <div className={styles.filters} role="group" aria-label="Filter by style">
        <button
          type="button"
          aria-pressed={filter === "all"}
          onClick={() => setFilter("all")}
          className={`${styles.filterChip} ${filter === "all" ? styles.filterChipActive : ""}`}
        >
          All kits <span className={styles.filterCount}>{joiningKits.length}</span>
        </button>
        {KIT_STYLES.map((option) => (
          <button
            key={option.value}
            type="button"
            aria-pressed={filter === option.value}
            title={option.blurb}
            onClick={() => setFilter(option.value)}
            className={`${styles.filterChip} ${filter === option.value ? styles.filterChipActive : ""}`}
          >
            {option.label} <span className={styles.filterCount}>{counts.get(option.value) ?? 0}</span>
          </button>
        ))}
      </div>

      <ul className={styles.grid}>
        {shown.map((kit, index) => (
          <li key={kit.slug} className={styles.card}>
            <button
              type="button"
              className={styles.cardPhotoButton}
              onClick={() => setOpenIndex(index)}
              aria-label={`View larger: ${kit.title}${kit.client ? `, ${kit.client}` : ""}`}
            >
              <Image
                src={photo(kit)}
                alt={altText(kit)}
                width={kit.width}
                height={kit.height}
                sizes="(min-width: 1024px) 23rem, (min-width: 640px) 50vw, 100vw"
                className={styles.cardPhoto}
                priority={index < 3}
              />
            </button>
            <div className={styles.cardBody}>
              {kit.client && <p className={styles.cardClient}>Made for {kit.client}</p>}
              <h2 className={styles.cardTitle}>{kit.title}</h2>
              <ul className={styles.itemList}>
                {kit.items.map((item) => (
                  <li key={item} className={styles.itemChip}>
                    {item}
                  </li>
                ))}
              </ul>
              <Link href={kitInquiryHref(kit)} className={styles.cardLink}>
                Get a quote for a kit like this
                <ArrowRightIcon className={styles.cardLinkIcon} aria-hidden="true" />
              </Link>
            </div>
          </li>
        ))}
      </ul>

      {openIndex !== null && shown[openIndex] && (
        <KitViewer kit={shown[openIndex]} position={`${openIndex + 1} of ${shown.length}`} onClose={close} onStep={step} />
      )}
    </section>
  );
}

function KitViewer({
  kit,
  position,
  onClose,
  onStep,
}: {
  kit: JoiningKit;
  position: string;
  onClose: () => void;
  onStep: (by: number) => void;
}) {
  // Escape closes, ←/→ step; the page behind doesn't scroll while it's open.
  useEffect(() => {
    function onKeyDown(event: KeyboardEvent) {
      if (event.key === "Escape") onClose();
      if (event.key === "ArrowRight") onStep(1);
      if (event.key === "ArrowLeft") onStep(-1);
    }
    document.addEventListener("keydown", onKeyDown);
    const previousOverflow = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    return () => {
      document.removeEventListener("keydown", onKeyDown);
      document.body.style.overflow = previousOverflow;
    };
  }, [onClose, onStep]);

  return (
    <div
      className={styles.viewerOverlay}
      role="dialog"
      aria-modal="true"
      aria-label={kit.title}
      onClick={(event) => {
        if (event.target === event.currentTarget) onClose();
      }}
    >
      <button type="button" onClick={onClose} aria-label="Close" className={styles.viewerClose}>
        <XMarkIcon aria-hidden="true" />
      </button>
      <button
        type="button"
        onClick={() => onStep(-1)}
        aria-label="Previous kit"
        className={`${styles.viewerNav} ${styles.viewerPrev}`}
      >
        <ChevronRightIcon aria-hidden="true" className={styles.viewerPrevIcon} />
      </button>
      <figure className={styles.viewerFigure}>
        <Image
          key={kit.slug}
          src={photo(kit)}
          alt={altText(kit)}
          width={kit.width}
          height={kit.height}
          sizes="90vw"
          className={styles.viewerPhoto}
        />
        <figcaption className={styles.viewerCaption}>
          <span>
            <strong>{kit.title}</strong>
            {kit.client ? ` · ${kit.client}` : ""}
          </span>
          <span className={styles.viewerPosition}>{position}</span>
        </figcaption>
      </figure>
      <button
        type="button"
        onClick={() => onStep(1)}
        aria-label="Next kit"
        className={`${styles.viewerNav} ${styles.viewerNext}`}
      >
        <ChevronRightIcon aria-hidden="true" />
      </button>
    </div>
  );
}
