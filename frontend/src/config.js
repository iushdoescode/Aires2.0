export const BRAND = 'AIRES'
export const INTERVIEW_PRICE = '$$$$'

export const MAX_FILE_BYTES = 5 * 1024 * 1024
export const ACCEPTED_EXT = ['pdf', 'doc', 'docx']

// VITE_API_URL:
//   empty                  -> no backend, use the mock data in src/data/mock.js
//   "/"                    -> backend on the same site (production: Vercel forwards /api to the API)
//   http://localhost:8000  -> backend on another address (local development)
const RAW_API_URL = (import.meta.env.VITE_API_URL || '').trim()
export const USE_BACKEND = RAW_API_URL !== ''
export const API_URL = RAW_API_URL === '/' ? '' : RAW_API_URL.replace(/\/+$/, '')
