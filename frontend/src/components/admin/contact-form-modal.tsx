"use client";

// ---------------------------------------------------------------------------
// <ContactFormModal> — add/edit popup for the /admin/database tabs
// ---------------------------------------------------------------------------
// One form for clients, leads and vendors (components/admin/
// database-page-client.tsx): name and phone are required, email is
// optional, and vendors get three more optional fields — type, description
// and location, plus a list of other people at the company, while leads get an optional contact person and role. A
// lead's Status and SD Status are set per campaign, in the campaign's table,
// not here. "add" mode starts blank; "edit" mode is pre-filled from the
// row. A campaign's page uses it too; a lead added there is a Database lead
// like any other, so it's in every campaign. Saving goes through lib/database-contacts.ts and any backend error is
// shown here instead of closing the modal.
import { useState, type FormEvent } from "react";
import { Button } from "@/components/button";
import { XMarkIcon } from "@/components/icons";
import {
  addContact,
  LEAD_SOURCE_OPTIONS,
  updateContact,
  type Contact,
  type ContactFields,
  type ContactType,
  type LeadSource,
  type VendorPerson,
} from "@/lib/database-contacts";
import styles from "@/styles/dashboard.module.css";

const EMPTY_FIELDS: ContactFields = {
  name: "",
  email: "",
  phone: "",
  vendorType: "",
  description: "",
  location: "",
  vendorContacts: [],
  contactPerson: "",
  contactRole: "",
  source: "",
};

const EMPTY_PERSON: VendorPerson = { name: "", role: "", phone: "", email: "" };

// Loose on purpose: only catches obvious typos. The backend applies the same
// check (routes/database_contacts.py, _clean_email).
const EMAIL_PATTERN = /^[^\s@]+@[^\s@]+$/;

export function ContactFormModal({
  type,
  typeLabel,
  initialContact,
  onClose,
  onSaved,
}: {
  type: ContactType;
  // Singular, lower-case: "client", "lead" or "vendor".
  typeLabel: string;
  // Present in edit mode, absent in add mode.
  initialContact?: Contact;
  onClose: () => void;
  onSaved: (contact: Contact) => void;
}) {
  const isEdit = initialContact !== undefined;
  const isVendor = type === "vendor";
  const isLead = type === "lead";
  const nameLabel = type === "lead" ? "Company name" : "Name";

  const [fields, setFields] = useState<ContactFields>(() =>
    initialContact
      ? {
          name: initialContact.name,
          email: initialContact.email,
          phone: initialContact.phone,
          vendorType: initialContact.vendorType,
          description: initialContact.description,
          location: initialContact.location,
          vendorContacts: initialContact.vendorContacts,
          contactPerson: initialContact.contactPerson,
          contactRole: initialContact.contactRole,
          source: initialContact.source,
        }
      : EMPTY_FIELDS,
  );
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);

  function setField(key: Exclude<keyof ContactFields, "vendorContacts">, value: string) {
    setFields((current) => ({ ...current, [key]: value }));
  }

  function setPerson(index: number, key: keyof VendorPerson, value: string) {
    setFields((current) => ({
      ...current,
      vendorContacts: current.vendorContacts.map((person, i) => (i === index ? { ...person, [key]: value } : person)),
    }));
  }

  function addPerson() {
    setFields((current) => ({ ...current, vendorContacts: [...current.vendorContacts, EMPTY_PERSON] }));
  }

  function removePerson(index: number) {
    setFields((current) => ({
      ...current,
      vendorContacts: current.vendorContacts.filter((_, i) => i !== index),
    }));
  }

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const trimmed: ContactFields = {
      name: fields.name.trim(),
      email: fields.email.trim(),
      phone: fields.phone.trim(),
      vendorType: isVendor ? fields.vendorType.trim() : "",
      description: isVendor ? fields.description.trim() : "",
      location: isVendor ? fields.location.trim() : "",
      // Rows left completely blank are dropped.
      vendorContacts: isVendor
        ? fields.vendorContacts
            .map((person) => ({
              name: person.name.trim(),
              role: person.role.trim(),
              phone: person.phone.trim(),
              email: person.email.trim(),
            }))
            .filter((person) => person.name || person.role || person.phone || person.email)
        : [],
      contactPerson: isLead ? fields.contactPerson.trim() : "",
      contactRole: isLead ? fields.contactRole.trim() : "",
      source: isLead ? fields.source : "",
    };
    if (!trimmed.name) {
      setError(`Enter a ${nameLabel.toLowerCase()}.`);
      return;
    }
    if (isLead && !trimmed.source) {
      setError("Pick where this lead came from.");
      return;
    }
    if (!trimmed.phone) {
      setError("Enter a phone number.");
      return;
    }
    if (trimmed.email && !EMAIL_PATTERN.test(trimmed.email)) {
      setError("That email address doesn't look right.");
      return;
    }
    if (trimmed.vendorContacts.some((person) => !person.name)) {
      setError("Give each extra contact a name.");
      return;
    }
    const badEmail = trimmed.vendorContacts.find((person) => person.email && !EMAIL_PATTERN.test(person.email));
    if (badEmail) {
      setError(`${badEmail.name}'s email address doesn't look right.`);
      return;
    }

    setSaving(true);
    setError(null);
    try {
      const saved = initialContact
        ? await updateContact(initialContact.id, trimmed)
        : await addContact(type, trimmed);
      onSaved(saved);
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : "Something went wrong. Please try again.");
      setSaving(false);
    }
  }

  return (
    <div className={styles.modalBackdrop} onClick={onClose}>
      <div
        role="dialog"
        aria-modal="true"
        aria-labelledby="contact-modal-title"
        className={styles.modalPanel}
        onClick={(event) => event.stopPropagation()}
      >
        <div className={styles.modalHeader}>
          <h2 id="contact-modal-title" className={styles.modalTitle}>
            {isEdit ? `Edit ${typeLabel}` : `Add ${typeLabel}`}
          </h2>
          <button type="button" onClick={onClose} aria-label="Close" className={styles.modalCloseButton}>
            <XMarkIcon className="h-5 w-5" />
          </button>
        </div>

        <form onSubmit={handleSubmit} className={styles.modalForm} noValidate>
          <div className={styles.formGrid}>
            <div className={styles.formGridFullSpan}>
              <label htmlFor="contactName" className={styles.formLabel}>
                {nameLabel}<span className={styles.requiredMark}>*</span>
              </label>
              <input
                id="contactName"
                type="text"
                autoFocus
                required
                value={fields.name}
                onChange={(event) => setField("name", event.target.value)}
                className={styles.formInput}
                disabled={saving}
              />
            </div>
            {isLead && (
              <>
                <div>
                  <label htmlFor="contactPerson" className={styles.formLabel}>
                    Contact person
                  </label>
                  <input
                    id="contactPerson"
                    type="text"
                    value={fields.contactPerson}
                    onChange={(event) => setField("contactPerson", event.target.value)}
                    className={styles.formInput}
                    disabled={saving}
                  />
                </div>
                <div>
                  <label htmlFor="contactRole" className={styles.formLabel}>
                    Role
                  </label>
                  <input
                    id="contactRole"
                    type="text"
                    placeholder="e.g. Marketing Head"
                    value={fields.contactRole}
                    onChange={(event) => setField("contactRole", event.target.value)}
                    className={styles.formInput}
                    disabled={saving}
                  />
                </div>
                <div>
                  <label htmlFor="contactSource" className={styles.formLabel}>
                    Source<span className={styles.requiredMark}>*</span>
                  </label>
                  <select
                    id="contactSource"
                    required
                    value={fields.source}
                    onChange={(event) => setField("source", event.target.value as LeadSource)}
                    className={styles.formInput}
                    disabled={saving}
                  >
                    <option value="" disabled>
                      Select a source
                    </option>
                    {LEAD_SOURCE_OPTIONS.map((option) => (
                      <option key={option.value} value={option.value}>
                        {option.label}
                      </option>
                    ))}
                  </select>
                </div>
              </>
            )}
            <div>
              <label htmlFor="contactPhone" className={styles.formLabel}>
                Phone no.<span className={styles.requiredMark}>*</span>
              </label>
              <input
                id="contactPhone"
                type="tel"
                required
                inputMode="tel"
                value={fields.phone}
                onChange={(event) => setField("phone", event.target.value)}
                className={styles.formInput}
                disabled={saving}
              />
            </div>
            <div>
              <label htmlFor="contactEmail" className={styles.formLabel}>
                Email
              </label>
              <input
                id="contactEmail"
                type="email"
                value={fields.email}
                onChange={(event) => setField("email", event.target.value)}
                className={styles.formInput}
                disabled={saving}
              />
            </div>

            {isVendor && (
              <>
                <div>
                  <label htmlFor="contactVendorType" className={styles.formLabel}>
                    Type
                  </label>
                  <input
                    id="contactVendorType"
                    type="text"
                    placeholder="e.g. Printing, Packaging"
                    value={fields.vendorType}
                    onChange={(event) => setField("vendorType", event.target.value)}
                    className={styles.formInput}
                    disabled={saving}
                  />
                </div>
                <div>
                  <label htmlFor="contactLocation" className={styles.formLabel}>
                    Location
                  </label>
                  <input
                    id="contactLocation"
                    type="text"
                    value={fields.location}
                    onChange={(event) => setField("location", event.target.value)}
                    className={styles.formInput}
                    disabled={saving}
                  />
                </div>
                <div className={styles.formGridFullSpan}>
                  <label htmlFor="contactDescription" className={styles.formLabel}>
                    Description
                  </label>
                  <textarea
                    id="contactDescription"
                    rows={3}
                    value={fields.description}
                    onChange={(event) => setField("description", event.target.value)}
                    className={styles.formTextarea}
                    disabled={saving}
                  />
                </div>
                <div className={styles.formGridFullSpan}>
                  <span className={styles.formLabel}>Other contacts</span>
                  {fields.vendorContacts.length === 0 && (
                    <p className={styles.vendorPersonHint}>The phone and email above are the main contact.</p>
                  )}
                  {fields.vendorContacts.map((person, index) => (
                    <div key={index} className={styles.vendorPersonRow}>
                      <input
                        type="text"
                        aria-label={`Contact ${index + 1} name`}
                        placeholder="Name"
                        value={person.name}
                        onChange={(event) => setPerson(index, "name", event.target.value)}
                        className={styles.formInput}
                        disabled={saving}
                      />
                      <input
                        type="text"
                        aria-label={`Contact ${index + 1} role`}
                        placeholder="Role"
                        value={person.role}
                        onChange={(event) => setPerson(index, "role", event.target.value)}
                        className={styles.formInput}
                        disabled={saving}
                      />
                      <input
                        type="tel"
                        inputMode="tel"
                        aria-label={`Contact ${index + 1} phone`}
                        placeholder="Phone"
                        value={person.phone}
                        onChange={(event) => setPerson(index, "phone", event.target.value)}
                        className={styles.formInput}
                        disabled={saving}
                      />
                      <input
                        type="email"
                        aria-label={`Contact ${index + 1} email`}
                        placeholder="Email"
                        value={person.email}
                        onChange={(event) => setPerson(index, "email", event.target.value)}
                        className={styles.formInput}
                        disabled={saving}
                      />
                      <button
                        type="button"
                        onClick={() => removePerson(index)}
                        aria-label={`Remove contact ${index + 1}`}
                        className={styles.modalCloseButton}
                        disabled={saving}
                      >
                        <XMarkIcon className="h-4 w-4" />
                      </button>
                    </div>
                  ))}
                  <Button type="button" variant="tertiary" onClick={addPerson} disabled={saving}>
                    + Add contact
                  </Button>
                </div>
              </>
            )}
          </div>

          {error && (
            <p role="alert" aria-live="polite" className={styles.formError}>
              {error}
            </p>
          )}

          <div className={styles.modalActions}>
            <div className={styles.modalActionsRight}>
              <Button type="button" variant="tertiary" onClick={onClose} disabled={saving}>
                Cancel
              </Button>
              <Button type="submit" variant="primary" disabled={saving}>
                {saving ? "Saving…" : isEdit ? "Save changes" : `Add ${typeLabel}`}
              </Button>
            </div>
          </div>
        </form>
      </div>
    </div>
  );
}
