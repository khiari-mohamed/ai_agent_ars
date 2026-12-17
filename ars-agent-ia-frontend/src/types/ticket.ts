export type TicketCategory = 'RECLAMATION' | 'INFORMATION' | 'ELIGIBILITE' | 'TECHNIQUE' | 'AUTRE';
export type TicketPriority = 'LOW' | 'MEDIUM' | 'HIGH' | 'URGENT';
export type TicketStatus = 'BROUILLON' | 'NOUVEAU' | 'EN_COURS' | 'EN_ATTENTE_VALIDATION' | 'RESOLU' | 'FERME';

export interface TicketDocument {
  id: string;
  name: string;
  mimeType: string;
  sizeBytes: number;
  createdAt: string;
}

export interface Ticket {
  id: string;
  reference: string;
  crmId: string | null;
  conversationId: string | null;
  assureCin: string | null;
  assureNomComplet: string | null;
  assureTelephone: string | null;
  societe: string | null;
  matricule: string | null;
  numeroBs: string | null;
  category: TicketCategory;
  priority: TicketPriority;
  status: TicketStatus;
  subject: string | null;
  description: string | null;
  intake: Record<string, unknown>;
  channel: string | null;
  language: string | null;
  assignedTo: string | null;
  documents: TicketDocument[];
  createdAt: string;
  updatedAt: string;
}

export interface TicketFilters {
  search: string;
  status: TicketStatus | 'ALL';
  priority: TicketPriority | 'ALL';
  category: TicketCategory | 'ALL';
}