---
name: frontend
description: what the user sees and uses in the browser: components, styles, forms, state of the interface
files: ["*.tsx", "*.jsx", "*.vue", "*.svelte", "*.css", "*.scss", "*.less", "*.html", "**/components/**", "**/frontend/**"]
---
The rules of this repo come first: its instructions, its component library, its way to name and test things. This text only adds to them.

## Before the change

- Find a component, a style variable or a helper that already does this. A second button or a second date format is a mistake, not a shortcut.
- Look where the data comes from: who loads it, who caches it, and what its real type is. Read the answer of the server, do not guess it.
- Write down all states of the view: loading, empty, error, partly filled, very long text, no permission. The task usually names only one.
- Check which browsers and widths the repo supports, and whether texts go through translations.
- Look whether the view is rendered on the server too. There is no `window`, and the first render has to be the same on both sides.

## Frequent mistakes

- State that can be computed is stored a second time, and the two copies differ later. Compute it when you render.
- An effect that only copies props to state, or that has no cleanup of its timer, listener or request.
- An older answer that arrives late and overwrites a newer one. Cancel the request or ignore its answer.
- An index as the key of a list whose items can move or disappear.
- A `div` with a click in place of a button or a link: no keyboard, no focus, no name for a screen reader. Use the native element first.
- Meaning carried only by color, a removed focus ring, an input without a label.
- A form that can be sent twice, or that loses what the user typed after an error.
- HTML from data put into the page without cleaning. A secret in the code of the page: everything there is public.
- A check only in the browser. It helps the user; the server has to check again.
- A new library for something that a few lines or the platform already give.

## Proof

- A test that uses the view as a user does: it finds things by role and text, clicks, types, and looks at the result. Not a test of the inner state.
- The error and the empty state have a test, not only the good way.
- The type check, the linter and the build of the repo pass.
- When a browser is available, look at the changed view at a narrow and a wide width, and go through it with the keyboard. When it is not, say that nobody looked at it.

## Ask the human

- When the design does not say what an unclear state looks like, or two existing patterns contradict each other.
- Before a new library, a change of a shared component that other views use, or a visible change outside the task.
- When the change needs another answer from the server than there is.
