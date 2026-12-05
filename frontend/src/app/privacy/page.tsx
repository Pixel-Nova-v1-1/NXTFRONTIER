import type { Metadata } from 'next'
import Link from 'next/link'

export const metadata: Metadata = {
  title: 'Privacy Policy | Nova Study',
  description: 'Learn how Nova Study collects, uses, and protects your information.',
}

const sections = [
  {
    title: 'Information Nova Study handles',
    paragraphs: [
      'Account information such as your email address, account identifier, and profile details is used to provide sign-in and keep your study data associated with your account.',
      'Study information includes subjects, uploaded notes and documents, extracted study content, tutor conversations, quizzes, assessment results, and learning progress that you create in the app.',
      'If you connect Google Classroom, Nova Study requests read-only access to your courses, your coursework, coursework materials, and Google Drive files. The app uses this access to show course work and to read attachments you choose to import. It does not create, edit, or submit Google Classroom work.',
    ],
  },
  {
    title: 'How information is used',
    paragraphs: [
      'Nova Study uses this information to operate your account, import and index study materials, track progress, and provide the learning tools you request.',
      'When you use AI features, your prompt and relevant study context may be sent to the configured AI provider to generate a response. Depending on the routing and fallback settings, providers may include Google Gemini, Groq, and NVIDIA NIM. Those providers process submitted content under their own terms and privacy practices.',
      'If you request dashboard video recommendations, saved mind-map labels are used when available. Otherwise, Nova Study temporarily extracts topics from study materials; if an AI provider is configured, up to 14 sanitized excerpts and tracked concepts may be sent to that provider for topic extraction. The extracted topics are not saved as a mind map. Topic labels, material titles, subject names, and section headings from up to four recent materials are sent to the YouTube Data API to find videos. Full document text is not sent to YouTube.',
      'We do not sell personal information or use Google user data for advertising.',
    ],
  },
  {
    title: 'Storage and service providers',
    paragraphs: [
      'The hosted service uses Supabase for authentication, its Postgres database for account and study records, and private Supabase Storage for uploaded files. Uploaded files are not stored in a public bucket; file links created by the app are temporary.',
      'The service also relies on Render for backend hosting, Vercel for frontend hosting, and Google APIs for YouTube recommendations and the Google Classroom features you enable. These providers process information as needed to provide their services.',
      'Google OAuth credentials are encrypted before Nova Study stores them. Your sign-in session is also kept in your browser so you can remain signed in.',
    ],
  },
  {
    title: 'Retention and your choices',
    paragraphs: [
      'Your study data remains in your account until you remove it or request account-data deletion. You can delete study materials from the app. Disconnecting Google Classroom removes the saved connection token from Nova Study, but does not delete materials you already imported; remove those separately. To revoke the Google authorization itself, also remove Nova Study from the third-party connections in your Google Account.',
      'There is not currently a self-service account deletion control. To ask a privacy question or request deletion of account-associated data, contact the support email listed on Nova Study’s Google OAuth consent screen.',
    ],
  },
  {
    title: 'Security and policy updates',
    paragraphs: [
      'Nova Study uses account-scoped access controls and takes steps to protect stored information. No online service can guarantee absolute security.',
      'This policy may be updated as the service changes. The effective date at the top of this page indicates the latest revision.',
    ],
  },
]

export default function PrivacyPage() {
  return (
    <main className="min-h-screen bg-background text-foreground">
      <div className="mx-auto max-w-3xl px-5 py-10 sm:px-8 sm:py-14">
        <nav className="flex items-center justify-between border-b border-border pb-4 text-sm">
          <Link href="/" className="font-semibold hover:text-primary">
            Nova Study
          </Link>
          <div className="flex gap-4 text-muted-foreground">
            <Link href="/terms" className="hover:text-foreground">
              Terms
            </Link>
            <Link href="/" className="hover:text-foreground">
              Home
            </Link>
          </div>
        </nav>

        <header className="py-9">
          <p className="text-sm font-medium text-primary">Nova Study</p>
          <h1 className="mt-2 text-3xl font-semibold tracking-tight sm:text-4xl">
            Privacy Policy
          </h1>
          <p className="mt-3 text-sm text-muted-foreground">Effective date: December 5, 2026</p>
          <p className="mt-5 leading-7 text-muted-foreground">
            This policy explains how Nova Study handles information when you use its adaptive
            learning workspace and optional Google Classroom connection.
          </p>
        </header>

        <div className="space-y-8">
          {sections.map((section) => (
            <section key={section.title} className="space-y-3">
              <h2 className="text-lg font-semibold">{section.title}</h2>
              {section.paragraphs.map((paragraph) => (
                <p key={paragraph} className="leading-7 text-muted-foreground">
                  {paragraph}
                </p>
              ))}
            </section>
          ))}
        </div>

        <footer className="mt-12 border-t border-border pt-5 text-sm text-muted-foreground">
          <Link href="/" className="hover:text-foreground">
            Back to Nova Study
          </Link>
        </footer>
      </div>
    </main>
  )
}
