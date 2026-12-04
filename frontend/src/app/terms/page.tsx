import type { Metadata } from 'next'
import Link from 'next/link'

export const metadata: Metadata = {
  title: 'Terms of Service | Nova Study',
  description: 'Terms for using the Nova Study learning workspace.',
}

const sections = [
  {
    title: 'Using the service',
    paragraphs: [
      'Nova Study provides tools for organizing study materials, tracking learning progress, and generating AI-assisted study support. You are responsible for keeping your account credentials secure and for activity performed through your account.',
      'Use the service lawfully and only with content you are allowed to upload, import, and process. Do not attempt to disrupt the service, bypass access controls, or use another person’s account or data without permission.',
    ],
  },
  {
    title: 'Your content',
    paragraphs: [
      'You retain your rights to the materials and other content you provide. You give Nova Study permission to store, process, and display that content only as needed to operate the features you use, including indexing materials, showing progress, and generating requested study responses.',
      'You are responsible for ensuring that you have the rights and permissions needed to use any material you upload or import.',
    ],
  },
  {
    title: 'Google Classroom and other providers',
    paragraphs: [
      'If you connect Google Classroom, you authorize Nova Study to use the read-only Google permissions shown during sign-in to display course information and import coursework or attachments you select. Google services remain subject to Google’s terms and policies. You can disconnect the integration in Nova Study and revoke access through your Google Account.',
      'Nova Study uses third-party hosting, storage, authentication, and AI providers to deliver the service. Their services are subject to their own terms and policies.',
    ],
  },
  {
    title: 'AI-generated study content',
    paragraphs: [
      'AI-generated explanations, summaries, quizzes, and recommendations may be incomplete or inaccurate. Review important information against your course materials and instructor guidance. Nova Study is a study aid, not a substitute for professional advice or official academic decisions.',
    ],
  },
  {
    title: 'Availability and changes',
    paragraphs: [
      'We work to keep Nova Study available and useful, but do not guarantee uninterrupted access, error-free operation, or permanent availability of any feature. Features may change or be discontinued. Keep your own copies of important original materials.',
      'The service is provided to the extent permitted by applicable law, without warranties that cannot be excluded. Nothing in these terms limits rights or remedies that applicable law does not allow to be limited.',
    ],
  },
  {
    title: 'Questions',
    paragraphs: [
      'For questions about these terms, use the support email listed on Nova Study’s Google OAuth consent screen.',
    ],
  },
]

export default function TermsPage() {
  return (
    <main className="min-h-screen bg-background text-foreground">
      <div className="mx-auto max-w-3xl px-5 py-10 sm:px-8 sm:py-14">
        <nav className="flex items-center justify-between border-b border-border pb-4 text-sm">
          <Link href="/" className="font-semibold hover:text-primary">
            Nova Study
          </Link>
          <div className="flex gap-4 text-muted-foreground">
            <Link href="/privacy" className="hover:text-foreground">
              Privacy
            </Link>
            <Link href="/" className="hover:text-foreground">
              Home
            </Link>
          </div>
        </nav>

        <header className="py-9">
          <p className="text-sm font-medium text-primary">Nova Study</p>
          <h1 className="mt-2 text-3xl font-semibold tracking-tight sm:text-4xl">
            Terms of Service
          </h1>
          <p className="mt-3 text-sm text-muted-foreground">Effective date: December 5, 2026</p>
          <p className="mt-5 leading-7 text-muted-foreground">
            These terms describe the basic conditions for using the Nova Study learning workspace.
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
