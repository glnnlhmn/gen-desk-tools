<!-- Path: docs/PROJECT_HISTORY.md -->
# Why I Built `gen-desk-tools`: A Project Manager's Story of Steering AI with Guardrails

If you look at `gen-desk-tools` from the outside, it looks like a collection of Python command-line utilities for checking code health, backing up files, generating documentation, and organizing scripts. From the inside, it is really the story of how I learned to run a software project like a product and engineering manager—with an AI collaborator doing the heavy lifting, and a set of practical guardrails keeping the work honest, repeatable, and safe.

I wrote this for technical recruiters, hiring managers, and technical project managers who care less about line-by-line syntax and more about how a project gets built, how quality is enforced without heroics, and how a non-traditional or PM-led workflow produces dependable software.

---

## The Spark: Days of Work Erased in an Instant

Every tool starts with a scar. While building my main project, `gen-desk`, a combination of AI edits and my own sloppiness overwrote days of work. Anyone who has worked with fast code generation knows that feeling: progress is rapid right up until something gets clobbered, and suddenly you are trying to piece back what changed, what broke, and what was supposed to stay untouched.

At the same time, the codebase was growing across multiple libraries and thousands of lines. Relying on memory or "being careful next time" does not scale. I needed a clear, repeatable way to manage multiple libraries so the same standards applied everywhere—and I needed a safety net that didn't depend on me remembering to run five manual steps every time I touched a file.

So I built `gen-desk-tools`. It does a great job taking care of itself, but its bigger job is serving as the control tower for `gen-desk`. Instead of treating quality, backups, and project structure as afterthoughts, I turned them into built-in habits and tools.

---

## Turning Raw Tool Noise into Structured Telemetry

Software teams already have great off-the-shelf tools to inspect code—tools that measure structural complexity, check type safety, catch style and bug patterns, and measure how much of the code is actually exercised by tests. The catch is that running several tools by hand produces piles of raw, uneven text. Feeding raw terminal dumps into an AI is slow, inconsistent, and wastes context and usage limits on formatting noise rather than decisions.

Instead, I built a pipeline that collects those standard checks and turns them into structured, consistent tables. When data comes out in a clean, predictable shape, two good things happen right away:

* **Speed and consistency:** The checks run fast and produce uniform output every time, rather than shifting whenever a tool prints slightly differently.
* **Lower AI overhead:** An AI can read structured rows and spot problem areas immediately without wading through thousands of lines of raw log chatter.

To make those findings genuinely actionable rather than just "numbers for the sake of numbers," I anchored them in established industry tools, Python standards (PEPs), and practical engineering best practices. A high complexity score or an untyped edge case isn't a vague complaint—it is a concrete signal pointing to where code is getting hard to maintain or easy to break.

---

## From Manual Pre-Commit Checks to Pull Request Discipline

Early on, my habit was to check things manually before committing. Manual checklists work—until you're tired, in a hurry, or juggling multiple changes, and one step slips through.

Moving those checks into automated GitHub Actions workflows changed that dynamic. Instead of trusting willpower, the pull process itself verifies formatting, type safety, test coverage, and complexity automatically. If something is off, the check catches it right there during the pull request rather than letting drift sneak into the main branch.

Pairing automation with pull requests also reshaped how I pace the work itself. Before adopting a strict PR habit, it was easy to bundle too much into one big push. Now I work in smaller, focused slices of code and commit more frequently. Smaller changes are easier to review, easier to reason about, and much easier to roll back or untangle if an assumption turns out wrong.

---

## Teaching AI the House Rules Through Skills and Measurable Bars

Left to its own devices, AI is enthusiastic—and occasionally creative in ways you didn't ask for. Two patterns stood out early on:

1. **Missed opportunities to share test setup:** When writing tests across multiple modules, AI often wouldn't naturally look for ways to share common test fixtures cleanly across a suite, leading to repetition instead of a cohesive setup.
2. **Docstring shrinkage:** Across passes, AI would frequently trim down both the depth and style of docstrings, losing helpful context about *why* a piece of code exists or how it fits into the bigger picture.

Encoding our conventions into **Gemini skills** was how I moved from repeating instructions every session to setting expectations upfront—so code has a much better shot at passing validation cleanly out of the box.

Just as important, I judge "out-of-the-box" quality by clear, objective numbers rather than vibes:

* **Complexity goes down, maintainability goes up:** I look for real reductions in structural complexity and improvements in maintainability scores, rather than letting complicated functions pile up.
* **Zero type or lint errors:** Static type checks have to come back at zero, and lint/style issues have to be resolved—not brushed aside.
* **100% test coverage—plus thoughtful rare-case decisions:** My tests aim for 100% coverage, and just as importantly, I make a deliberate point to pause and ask whether rare or awkward edge cases deserve dedicated tests. Not every hypothetical edge case needs a test, but deciding consciously—rather than forgetting—is part of running a disciplined engineering bar.

---

## Managing AI Like a Development Team

The clearest mental model for how I run this project is **treating AI like a development team I am overseeing**. A good engineering or product manager doesn't micromanage every keystroke, and doesn't blindly accept every draft either.

When structured telemetry highlights problems, I use a **decision table** workflow:

1. Turn the findings into a clear table of issues.
2. Have AI generate distinct approaches for each problem along with a recommendation.
3. Review the options, do my own research, and choose the best approach for the project.

That division of labor plays to everyone's strengths. AI is fast at generating options, drafting implementations, and filling out repetitive structure. My job as PM is setting priorities, guarding scope, questioning trade-offs, verifying that changes match real needs, and keeping the codebase moving forward in steady, verifiable steps.

---

## Why This Matters Beyond Code

If you're reading this as a recruiter, hiring manager, or technical PM, `gen-desk-tools` is really a window into how I think about delivery and risk. You don't need to write every line of code by hand to run a high-standard technical effort—you *do* need clear goals, fast feedback loops, automated guardrails, small batch sizes, and human judgment on trade-offs.

Building `gen-desk-tools` started as a way to stop losing work and keep `gen-desk` healthy. Along the way, it became a practical lab for turning good project-management habits into working software.