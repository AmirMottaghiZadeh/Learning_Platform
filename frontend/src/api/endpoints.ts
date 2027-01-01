import { apiClient, unwrapList } from "./client";
import {
  AuthTokenResponse,
  CalculatorCategoryRef,
  CalculatorDetail,
  CalculatorListItem,
  Chapter,
  Dashboard,
  LegalPage,
  MyAccess,
  Catalog,
  PriceQuote,
  CheckoutResult,
  BillingOrder,
  LessonDrug,
  LessonDrugSearchResult,
  LessonGroup,
  LexicompDrug,
  LexicompInteraction,
  MedscapeArticleDetail,
  MedscapeArticleListItem,
  MedscapeCategoryNode,
  MedscapeImage,
  MedscapeKind,
  Mistake,
  OfflineDataset,
  OfflineLicense,
  OfflinePackageInfo,
  OfflinePackageUrls,
  PlanChapter,
  PlanToday,
  McqaTree,
  QuizAnswerResult,
  QuizOverview,
  QuizPreview,
  QuizResult,
  QuizSession,
  Statistics,
  StudyPlan,
  StudyPlanItem,
  SupplementCategory,
  SupplementMonograph,
  SupplementMonographListItem,
  SupplementStore,
  UptodateArticle,
  UptodateImage,
  UptodateSearchPage,
  UptodateSearchResult,
  UptodateSearchSuggestion,
  IranDrugBrand,
  IranDrugBrandPage,
  AtcPlanConfig,
  AtcPlanGroup,
  AtcPlanPreview,
  OtpPurpose,
  OtpRequestResponse,
  ReleaseCheck,
  AppAnnouncement,
  AnnouncementEvent,
  User,
} from "./types";

// --- auth ---------------------------------------------------------------

export const authApi = {
  requestEmailOtp: (email: string) => apiClient.post<{email: string; code_length: number; expires_in: number; resend_in: number}>("/auth/email-otp/request/", {email}).then(r => r.data),
  verifyEmailOtp: (email: string, code: string, recovery = false) =>
    apiClient.post<AuthTokenResponse>("/auth/email-otp/verify/", { email, code, recovery }).then(r => r.data),
  login: (body: { username: string; password: string; device_name?: string }) =>
    apiClient.post<AuthTokenResponse>("/auth/login/", body).then((r) => r.data),
  refresh: (refresh_token: string) =>
    apiClient
      .post<AuthTokenResponse>("/auth/refresh/", { refresh_token }, {
        skipAuth: true,
      } as never)
      .then((r) => r.data),
  logout: () => apiClient.post("/auth/logout/").then((r) => r.data),
  me: () => apiClient.get<User>("/auth/me/").then((r) => r.data),
  // SMS code for signing up ("signup") or for a forgotten password ("reset").
  requestOtp: (body: { phone: string; purpose: OtpPurpose }) =>
    apiClient.post<OtpRequestResponse>("/auth/otp/request/", body).then((r) => r.data),
  verifyOtp: (body: { phone: string; purpose: OtpPurpose; code: string; device_name?: string }) =>
    apiClient.post<AuthTokenResponse>("/auth/otp/verify/", body).then((r) => r.data),
  setPassword: (body: { new_password: string; new_password_confirm: string; name?: string; current_password?: string }) =>
    apiClient.post<User>("/auth/password/set/", body).then((r) => r.data),
  onboarding: (body: { language: "fa" | "en"; learning_plan: AtcPlanConfig | null }) =>
    apiClient.post<User>("/auth/onboarding/", body).then((r) => r.data),
};

// Guest access, switched on from the console (/ops/access/): the app opens
// without signing in, each visitor on a throwaway account of their own.
export const guestApi = {
  status: () =>
    apiClient.get<{ enabled: boolean }>("/guest/status/", { skipAuth: true } as never).then((r) => r.data),
  start: () =>
    apiClient.post<AuthTokenResponse>("/guest/session/", null, { skipAuth: true } as never).then((r) => r.data),
};

// The app's published versions (backend apps.releases), checked on opening.
export const releaseApi = {
  check: (platform: "android" | "ios", versionCode: number) =>
    apiClient
      .get<ReleaseCheck>("/app/release/", {
        params: { platform, version_code: versionCode },
        skipAuth: true,
      } as never)
      .then((r) => r.data),
};

// Messages from the admin (backend apps.announcements), shown on home.
export const announcementsApi = {
  list: (versionCode: number, pwaState: "browser" | "standalone" | "native") =>
    apiClient.get<AppAnnouncement[]>("/announcements/", { params: { version_code: versionCode, pwa_state: pwaState } }).then((r) => r.data),
  event: (id: number, event: AnnouncementEvent) =>
    apiClient.post(`/announcements/${id}/event/`, { event }).then(() => undefined),
};

// --- drug knowledge ---------------------------------------------------

// --- lessons -------------------------------------------------------------

export const lessonsApi = {
  groups: () => apiClient.get<LessonGroup[]>("/lessons/groups/").then((r) => r.data),
  chapter: (code: string) =>
    apiClient.get<Chapter>(`/lessons/chapters/${code}/`).then((r) => r.data),
  saveProgress: (code: string, body: { drug_slug?: string; scroll_pct?: number }) =>
    apiClient.post<Chapter>(`/lessons/chapters/${code}/`, body).then((r) => r.data),
  drug: (slug: string) => apiClient.get<LessonDrug>(`/lessons/drugs/${slug}/`).then((r) => r.data),
  // Drugs by English or Persian name, best match first.
  search: (q: string) =>
    apiClient.get<LessonDrugSearchResult[]>("/lessons/search/", { params: { q } }).then((r) => r.data),
};

// --- supplement and herbal stores ---------------------------------------

export const supplementsApi = {
  /** Every shelf of a store, with how many monographs sit on it. */
  categories: (store: SupplementStore) =>
    apiClient
      .get<{ store: SupplementStore; categories: SupplementCategory[] }>("/supplements/categories/", { params: { store } })
      .then((r) => r.data.categories),
  /** The monographs on one shelf -- or, given `q`, every match in the store. */
  monographs: (store: SupplementStore, { category, q }: { category?: string; q?: string } = {}) =>
    apiClient
      .get<{ store: SupplementStore; items: SupplementMonographListItem[] }>("/supplements/monographs/", {
        params: { store, category, q },
      })
      .then((r) => r.data.items),
  /** One monograph. `q` narrows the product list by product name or company,
   * without a second round trip for the sections. */
  monograph: (store: SupplementStore, id: number, q?: string) =>
    apiClient
      .get<SupplementMonograph>(`/supplements/monographs/${id}/`, { params: { store, q } })
      .then((r) => r.data),
};

// --- the site's pages -----------------------------------------------------

export const siteApi = {
  legal: (slug: "terms" | "privacy") => apiClient.get<LegalPage>(`/app/legal/${slug}/`).then((r) => r.data),
};

// --- billing ------------------------------------------------------------

export const billingApi = {
  me: () => apiClient.get<MyAccess>("/billing/me/").then((r) => r.data),
  catalog: () => apiClient.get<Catalog>("/billing/catalog/").then((r) => r.data),
  quote: (price_id: number, discount_code = "") =>
    apiClient.post<PriceQuote>("/billing/quote/", { price_id, discount_code }).then((r) => r.data),
  checkout: (body: { price_id: number; discount_code?: string; gateway?: string; client: "web" | "android" }) =>
    apiClient.post<CheckoutResult>("/billing/checkout/", body).then((r) => r.data),
  orders: () => apiClient.get<BillingOrder[]>("/billing/orders/").then((r) => r.data),
};

// --- me ---------------------------------------------------------------

export const meApi = {
  dashboard: () => apiClient.get<Dashboard>("/me/dashboard/").then((r) => r.data),
  statistics: () => apiClient.get<Statistics>("/me/statistics/").then((r) => r.data),
  mistakes: () => apiClient.get<Mistake[]>("/me/mistakes/").then((r) => r.data),
  resolveMistake: (id: number) =>
    apiClient.post<Mistake>(`/me/mistakes/${id}/resolve/`).then((r) => r.data),
  restoreMistakes: () =>
    apiClient.post<Mistake[]>("/me/mistakes/restore/").then((r) => r.data),
  plan: () => apiClient.get<StudyPlan>("/me/plan/").then((r) => r.data),
  planGroups: () => apiClient.get<AtcPlanGroup[]>("/me/plan/groups/").then((r) => r.data),
  previewPlan: (body: AtcPlanConfig) => apiClient.post<AtcPlanPreview>("/me/plan/atc/", body).then((r) => r.data),
  savePlan: (body: AtcPlanConfig) => apiClient.put<StudyPlan>("/me/plan/atc/", body).then((r) => r.data),
  planToday: () => apiClient.get<PlanToday>("/me/plan/today/").then((r) => r.data),
  planChapter: (code: string) => apiClient.get<PlanChapter>(`/me/plan/atc/${encodeURIComponent(code)}/`).then((r) => r.data),
  // The home screen's plan box: today and this week, without every topic's progress.
  planTodayBrief: () =>
    apiClient.get<PlanToday>("/me/plan/today/", { params: { brief: 1 } }).then((r) => r.data),
  completePlanItem: (id: number) =>
    apiClient.post<StudyPlanItem>(`/me/plan/items/${id}/complete/`).then((r) => r.data),
  skipPlanItem: (id: number) =>
    apiClient.post<StudyPlanItem>(`/me/plan/items/${id}/skip/`).then((r) => r.data),
};

// --- Quiz -----------------------------------------------------------

export type SearchPageArgs = { limit?: number; offset?: number; section?: string; signal?: AbortSignal };

/** Iranian market brands (IFDA stock data): brand, generic name, supplier. */
export const iranBrandsApi = {
  list: ({ search = "", ingredient = "", page = 1, pageSize = 30, signal }: {
    search?: string; ingredient?: string; page?: number; pageSize?: number; signal?: AbortSignal;
  } = {}) =>
    apiClient
      .get<IranDrugBrandPage>("/drugs/brands/", { signal, params: { search, ingredient, page, page_size: pageSize } })
      .then((r) => r.data),
  byDrug: (slug: string, signal?: AbortSignal) =>
    apiClient
      .get<{ ingredient: string; count: number; results: IranDrugBrand[] }>(`/drugs/brands/by-drug/${slug}/`, { signal })
      .then((r) => r.data),
};

export const uptodateApi = {
  search: (search: string, limit = 25) =>
    apiClient
      .get<UptodateSearchResult[]>("/uptodate/topics/", { params: { search, limit } })
      .then((r) => r.data),
  searchPage: (search: string, { limit = 30, offset = 0, section = "", signal }: SearchPageArgs = {}) =>
    apiClient
      .get<UptodateSearchPage>("/uptodate/topics/", { signal, params: { search, limit, offset, section, paged: 1 } })
      .then((r) => r.data),
  // The search box's tags alone: no ranking, no section or date reads, so the
  // menu can open before the (heavier) page response for the same keystroke.
  suggestions: (search: string, signal?: AbortSignal) =>
    apiClient
      .get<UptodateSearchSuggestion[]>("/uptodate/suggestions/", { signal, params: { search } })
      .then((r) => r.data),
  topic: (id: string) =>
    apiClient.get<UptodateArticle>(`/uptodate/topics/${id}/`).then((r) => r.data),
  topicAtAnchor: (id: string, contentHash: string, anchor: string) =>
    apiClient.get<UptodateArticle>(`/uptodate/topics/${id}/`, {
      params: { search_content_hash: contentHash, search_anchor: anchor },
    }).then((r) => r.data),
  image: (id: string) =>
    apiClient.get<UptodateImage>(`/uptodate/images/${id}/`).then((r) => r.data),
};

export const lexicompApi = {
  search: (search: string, limit = 20) =>
    apiClient
      .get<LexicompDrug[]>("/lexicomp/drugs/", { params: { search, limit } })
      .then((r) => r.data),
  checkInteractions: (genericIds: number[]) =>
    apiClient
      .post<LexicompInteraction[]>("/lexicomp/interactions/", { generic_ids: genericIds })
      .then((r) => r.data),
};

// Encrypted packages for reading UpToDate/Lexicomp without the network (see
// src/offline). Download links point straight at the bucket.
export const offlineApi = {
  packages: () => apiClient.get<OfflinePackageInfo[]>("/offline/packages/").then((r) => r.data),
  urls: (dataset: OfflineDataset, build?: string) =>
    apiClient
      .post<OfflinePackageUrls>(`/offline/packages/${dataset}/urls/`, build ? { build } : {})
      .then((r) => r.data),
  license: (dataset: OfflineDataset, build: string, publicKey?: string) =>
    apiClient
      .post<OfflineLicense>(`/offline/packages/${dataset}/license/`, { build, public_key: publicKey ?? "" })
      .then((r) => r.data),
};

export const calculatorsApi = {
  // Unpaginated by design -- the client groups the full set by clinical
  // category and filters it client-side (see calculatorCategories.ts).
  list: () => apiClient.get("/calculators/").then((r) => unwrapList<CalculatorListItem>(r.data)),
  // The full category tree, independent of the calculator list -- see
  // calculatorCategories.ts for why grouping needs this rather than just
  // each calculator's own (few) category tags.
  categories: () =>
    apiClient.get("/calculators/categories/").then((r) => unwrapList<CalculatorCategoryRef>(r.data)),
  detail: (slug: string) =>
    apiClient.get<CalculatorDetail>(`/calculators/${slug}/`).then((r) => r.data),
};

export const medscapeApi = {
  // Too many disease articles (~3200) to fetch as one list and group
  // client-side the way calculators does -- tree() returns just the small
  // category/specialty taxonomy with counts; articles are fetched by
  // specialty or by search, both on demand.
  tree: (kind: MedscapeKind) =>
    apiClient.get<MedscapeCategoryNode[]>("/medscape/tree/", { params: { kind } }).then((r) => r.data),
  bySpecialty: (kind: MedscapeKind, category: string, specialty: string) =>
    apiClient
      .get("/medscape/articles/", { params: { kind, category, specialty } })
      .then((r) => unwrapList<MedscapeArticleListItem>(r.data)),
  // Only meaningful where latest_update is populated (guidelines with a
  // "Latest Guidance Updates"-style section -- about a quarter of them);
  // rows without one are excluded server-side rather than sorted last.
  recentlyUpdated: (kind: MedscapeKind, category: string, specialty: string, limit = 8) =>
    apiClient
      .get("/medscape/articles/", { params: { kind, category, specialty, recent: 1, limit } })
      .then((r) => unwrapList<MedscapeArticleListItem>(r.data)),
  search: (kind: MedscapeKind, search: string) =>
    apiClient
      .get("/medscape/articles/", { params: { kind, search } })
      .then((r) => unwrapList<MedscapeArticleListItem>(r.data)),
  detail: (slug: string) =>
    apiClient.get<MedscapeArticleDetail>(`/medscape/articles/${slug}/`).then((r) => r.data),
  // Images are fetched as base64 (same shape as uptodateApi.image) rather
  // than pointing <Image> straight at the API URL, since that would need
  // the auth header React Native's Image doesn't attach for us.
  image: (id: number) =>
    apiClient.get<MedscapeImage>(`/medscape/images/${id}/`).then((r) => r.data),
};

export const quizApi = {
  overview: () => apiClient.get<QuizOverview>("/quiz/overview/").then((r) => r.data),
  preview: (category: string, atcCode: string, count: number) =>
    apiClient
      .get<QuizPreview>("/quiz/preview/", { params: { category, atc_code: atcCode, count } })
      .then((r) => r.data),
  start: (
    body:
      | { category: string; atc_code?: string; count: number; source?: "bank" | "mcqa" }
      | { ingredient_slug: string },
  ) => apiClient.post<QuizSession>("/quiz/start/", body).then((r) => r.data),
  mcqaTree: () => apiClient.get<McqaTree>("/quiz/mcqa/tree/").then((r) => r.data),
  answer: (
    sessionId: number,
    body: { question_id: number; selected_index: number; client_answered_at?: string },
  ) =>
    apiClient
      .post<QuizAnswerResult>(`/quiz/${sessionId}/answer/`, body)
      .then((r) => r.data),
  finish: (sessionId: number) =>
    apiClient.post<QuizResult>(`/quiz/${sessionId}/finish/`).then((r) => r.data),
  reviewMistakes: (sessionId: number) =>
    apiClient.post<QuizSession>(`/quiz/${sessionId}/review-mistakes/`).then((r) => r.data),
};
