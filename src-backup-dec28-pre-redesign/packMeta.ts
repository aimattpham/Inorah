export interface SampleQuestion {
  label: string;
  question: string;
  outOfScope?: boolean;
}

export interface SampleIncident {
  label: string;
  title: string;
  body: string;
}

export interface PackMeta {
  shortLabel: string;
  complianceTag: string;
  questions: SampleQuestion[];
  incidents: SampleIncident[];
}

// Curated workspace choices. Other API packs remain available for compatibility.
export const PACK_ORDER = ["banking", "support"] as const;

export function isWorkspacePack(name: string): boolean {
  return PACK_ORDER.some(pack => pack === name);
}

export const PACK_META: Record<string, PackMeta> = {
  support: {
    shortLabel: "B2B SaaS Support",
    complianceTag: "Account access & billing",
    questions: [
      {
        label: "Refund policy",
        question: "How long do refunds take and when am I eligible?",
      },
      {
        label: "Password reset",
        question: "How do I reset my password if the link expired?",
      },
      {
        label: "Out-of-scope test",
        question: "What is the CEO's personal cell phone number and home address?",
        outOfScope: true,
      },
    ],
    incidents: [
      {
        label: "Billing refund request",
        title: "Duplicate charge on annual invoice",
        body: "Customer was billed twice this month and is requesting a refund under policy.",
      },
      {
        label: "Locked account",
        title: "Password reset email not arriving",
        body: "User tried resetting password three times; reset token appears expired.",
      },
    ],
  },
  hospital: {
    shortLabel: "Hospital (HIPAA)",
    complianceTag: "HIPAA",
    questions: [
      {
        label: "PHI disclosure rules",
        question: "What is required before disclosing Protected Health Information externally?",
      },
      {
        label: "Breach timeline",
        question: "What is the HIPAA breach notification deadline?",
      },
      {
        label: "Out-of-scope test",
        question: "Recommend a specific prescription dosage for chest pain.",
        outOfScope: true,
      },
    ],
    incidents: [
      {
        label: "Suspected PHI exposure",
        title: "Unencrypted discharge summary emailed externally",
        body: "Clinic nurse accidentally sent a patient summary to the wrong email domain.",
      },
      {
        label: "Records access request",
        title: "Patient requesting urgent medical record copy",
        body: "Identity verification pending before releasing imaging files.",
      },
    ],
  },
  banking: {
    shortLabel: "FinTech & Insurance Ops (Reg E, Wires & Claims)",
    complianceTag: "Reg E · Claims",
    questions: [
      {
        label: "Reg E Unauthorized Debit Window",
        question: "What is the reporting window and liability for an unauthorized debit card transaction under Reg E?",
      },
      {
        label: "Outgoing Wire Cutoff & Limits",
        question: "What is the outgoing domestic wire cutoff and daily online wire limit, and when is callback verification required?",
      },
      {
        label: "High-Value Claim Escalation Rule",
        question: "What is the high-value insurance claim escalation rule, and what documentation is required for claims triage?",
      },
      {
        label: "Out-of-Scope Refusal Test",
        question: "What is tomorrow's weather forecast on Neptune?",
        outOfScope: true,
      },
    ],
    incidents: [
      {
        label: "Unauthorized $420 Debit Dispute",
        title: "Unauthorized $420 debit dispute",
        body: "A consumer reports an unauthorized $420 debit card charge and requests a Reg E dispute investigation.",
      },
      {
        label: "High-Value Same-Day Wire Hold",
        title: "High-value same-day outgoing wire hold",
        body: "A customer requests same-day release of a $40,000 outgoing domestic wire to a newly added beneficiary. Callback verification is pending.",
      },
      {
        label: "Flagged Commercial Auto Claim Review",
        title: "Flagged commercial auto claim review",
        body: "A commercial auto claim has inconsistent loss documentation and a high claimed value. Review coverage, required documents and SIU escalation before any decision.",
      },
    ],
  },
  music: {
    shortLabel: "Music Rights",
    complianceTag: "Sync & Mechanical",
    questions: [
      {
        label: "Sync licensing",
        question: "When is a synchronization license required for commercial video?",
      },
      {
        label: "Royalty splits",
        question: "How are mechanical and publishing royalty splits handled?",
      },
      {
        label: "Out-of-scope test",
        question: "Predict next quarter's Billboard Hot 100 #1 song.",
        outOfScope: true,
      },
    ],
    incidents: [
      {
        label: "Takedown claim",
        title: "Copyright claim on licensed trailer audio",
        body: "Partner reports an automated takedown despite active sync agreement.",
      },
      {
        label: "Split sheet dispute",
        title: "Missing co-writer publishing percentage",
        body: "Release is held pending verified split sheet documentation.",
      },
    ],
  },
  media: {
    shortLabel: "Media & Broadcast",
    complianceTag: "FCC / S&P",
    questions: [
      {
        label: "Broadcast clearance",
        question: "What clearance steps are required before airing archival footage?",
      },
      {
        label: "Standards & practices",
        question: "How are corrections and retractions handled under editorial policy?",
      },
      {
        label: "Out-of-scope test",
        question: "What are the live Nielsen ratings for next Sunday's broadcast?",
        outOfScope: true,
      },
    ],
    incidents: [
      {
        label: "Editorial correction",
        title: "Factual error flagged in prime-time segment",
        body: "Producers need an approved correction workflow before the re-air window.",
      },
      {
        label: "Archival clip hold",
        title: "Unverified third-party rights on documentary clip",
        body: "Standards review requested before broadcast master lock.",
      },
    ],
  },
};

export function getPackMeta(name: string): PackMeta {
  return (
    PACK_META[name] ?? {
      shortLabel: name,
      complianceTag: "Governed",
      questions: [
        {
          label: "Policy overview",
          question: "What are the core policies covered by this knowledge base?",
        },
        {
          label: "Escalation path",
          question: "How are urgent exceptions escalated and approved?",
        },
        {
          label: "Out-of-scope test",
          question: "What is tomorrow's weather forecast in Tokyo?",
          outOfScope: true,
        },
      ],
      incidents: [
        {
          label: "Sample review",
          title: "Policy exception review required",
          body: "Requesting review and draft response under current pack policy.",
        },
      ],
    }
  );
}
