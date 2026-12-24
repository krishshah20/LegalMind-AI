import { ArrowRight } from 'lucide-react'
import type { ReactNode } from 'react'
import { Link } from 'react-router'
import { useTitle } from '../ui/kit'
import { Logo } from '../ui/Logo'

const Mark = ({ children }: { children: ReactNode }) => <span className="bg-[#f8cfdb] text-[#14221e] [box-decoration-break:clone]">{children}</span>

/** One problem, seen by both assistants: first the paper, then the person who can help. */
export function Landing() {
  useTitle('Understand legal papers and find a lawyer')
  return (
    <div className="bg-paper min-h-dvh">
      <header className="on-rail bg-rail text-white">
        <div className="mx-auto flex max-w-[72rem] items-center justify-between gap-4 px-10 py-5 max-md:px-4">
          <Logo onDark />
          <nav aria-label="Account" className="flex items-center gap-2">
            <Link to="/login" className="hover:bg-rail-raised rounded-control px-4 py-2.5 text-sm font-semibold">Log in</Link>
            <Link to="/register" className="rounded-control bg-white px-4 py-2.5 text-sm font-semibold text-[#17443a] hover:bg-[#e8eeea] max-sm:hidden">Create an account</Link>
          </nav>
        </div>
        <div className="mx-auto max-w-[72rem] px-10 pt-16 pb-20 max-md:px-4 max-md:pt-10 max-md:pb-12">
          <h1 className="max-w-[17ch] font-serif text-[clamp(2.5rem,6vw,4.4rem)] leading-[1.04] font-medium tracking-[-0.025em]">Understand the paper. Then find the lawyer.</h1>
          <p className="text-rail-text mt-6 max-w-[52ch] text-[1.12rem] leading-relaxed">Two assistants, in English, Hindi and Gujarati. One reads your legal documents and shows where each answer comes from. The other finds lawyers for your problem and tells you about their past cases.</p>
          <div className="mt-8 flex flex-wrap items-center gap-3">
            <Link to="/register" className="rounded-control inline-flex min-h-12 items-center gap-2 bg-[#e2668a] px-6 font-semibold text-[#2b0a15] hover:bg-[#ec7f9e]">Start with a document<ArrowRight size={18} aria-hidden="true" /></Link>
          </div>
        </div>
      </header>

      <main>
        <section className="mx-auto grid max-w-[72rem] grid-cols-1 gap-x-16 gap-y-14 px-10 py-20 max-md:px-4 max-md:py-12 lg:grid-cols-2">
          <article>
            <h2 className="title">Ask your documents</h2>
            <p className="text-muted mt-2 max-w-[48ch]">Upload an agreement, a notice or a photo of a page. Get a summary, a review of the risks, a comparison of two documents, or an answer to your own question.</p>
            <figure className="panel mt-7 p-6">
              <p className="font-serif text-[1.25rem]">When will I get my deposit back?</p>
              <p className="mt-3">Within 30 days of leaving the flat.<span className="cite">1</span></p>
              <blockquote className="border-line mt-5 border-t pt-4 font-serif leading-relaxed"><span className="text-muted font-sans text-sm">lease.pdf, page 2</span><br />The Tenant pays a deposit of 75,000 rupees, <Mark>returned within 30 days of leaving.</Mark></blockquote>
              <figcaption className="text-muted mt-4 text-sm">An example. Every answer opens the words it came from.</figcaption>
            </figure>
          </article>
          <article>
            <h2 className="title">Ask about lawyers</h2>
            <p className="text-muted mt-2 max-w-[48ch]">Describe the problem in your own words. See who handles it near you, what they charge, and how their past cases ended. Law firms can look for lawyers to hire.</p>
            <figure className="panel mt-7 p-6">
              <p className="font-serif text-[1.25rem]">My landlord in Pune will not return my deposit.</p>
              <p className="mt-3 font-semibold">Adv. Neha Agarwal, Pune</p>
              <p className="text-muted text-sm">Rent and tenancy, 15 years of practice</p>
              <p className="border-line mt-5 border-t pt-4 font-serif leading-relaxed"><span className="text-muted font-sans text-sm">Why this lawyer</span><br /><Mark>Handles tenancy, works in Pune, within your budget.</Mark></p>
              <figcaption className="text-muted mt-4 text-sm">An example. All 200 lawyers in this version are made up for testing.</figcaption>
            </figure>
          </article>
        </section>

        <section className="border-line border-t">
          <div className="mx-auto grid max-w-[72rem] grid-cols-1 gap-x-16 gap-y-8 px-10 py-16 max-md:px-4 max-md:py-12 lg:grid-cols-[minmax(0,1fr)_minmax(0,2fr)]">
            <h2 className="title max-w-[14ch]">What to know before you rely on it</h2>
            <ul className="divide-line border-line divide-y border-y">
              {[
                ['It explains, it does not advise.', 'Use it to understand a paper and prepare questions. For a decision, speak to a lawyer.'],
                ['Your documents are yours.', 'Other accounts cannot see them, and you can delete them. AI services process their text to write the answers.'],
                ['No lawyer is called the best.', 'Lawyers are listed by type of case, distance, language, budget and experience. Reviews do not change the order.'],
              ].map(([title, text]) => <li key={title} className="py-4"><p className="font-semibold">{title}</p><p className="text-muted mt-0.5 max-w-[62ch]">{text}</p></li>)}
            </ul>
          </div>
        </section>
      </main>
    </div>
  )
}
