function element(tag, text, className) {
  const node = document.createElement(tag);
  if (text) node.textContent = text;
  if (className) node.className = className;
  return node;
}

function source(item) {
  const link = element("a", "Internet Archive source");
  const id = item.id ?? item.book;
  if (/^[A-Za-z0-9][A-Za-z0-9._-]{0,99}$/.test(id) && !id.includes("..")) {
    link.href = "https://archive.org/details/" + encodeURIComponent(id);
    link.target = "_blank";
    link.rel = "noopener noreferrer";
  }
  return link;
}

function bookCard(book, current = false) {
  const card = element("article", "", "archive-book");
  card.append(element("h4", book.title), element("p",
    [book.author, book.published, book.publisher, book.subject].filter(Boolean).join(" · "), "muted"));
  if (book.unavailable) card.append(element("p", "No eligible text passed verification.", "muted"));
  if (book.pages) card.append(element("p", `Passage ${book.page} of ${book.pages}`));
  if (book.shelf) card.append(element("p", book.shelf === "bookshelf" ? "Bookshelf" : "Reading list", "muted"));
  if (book.description) card.append(element("p", book.description));
  if (current && book.passage) card.append(element("blockquote", book.passage, "archive-passage"));
  card.append(source(book), element("p", "Source rights declaration · " + book.rights, "muted"));
  return card;
}

export function archiveReading(report) {
  const panel = element("section", "", "archive-reader");
  panel.append(element("h3", "Internet Archive"));
  if (!report) {
    panel.append(element("p", "Loading reading records…", "muted"));
    return panel;
  }
  panel.append(element("p", report.enabled ? "Online discovery enabled" : "Online discovery disabled", "muted"));
  if (report.pending) panel.append(element("p", "A public request is pending.", "muted"));
  if (report.message) panel.append(element("p", report.message, "muted"));
  if (report.current) panel.append(element("h3", "Open book"), bookCard(report.current, true));
  const books = report.books ?? [];
  const notes = report.notes ?? [];
  panel.append(element("h3", "Discovered books"));
  if (!books.length) panel.append(element("p", "The inhabitant has yet to discover a book here.", "muted"));
  for (const book of books) panel.append(bookCard(book));
  panel.append(element("h3", "Reading notes"));
  if (!notes.length) panel.append(element("p", "The inhabitant has yet to write a reading note.", "muted"));
  for (const note of notes) {
    const card = element("article", "", "archive-book");
    card.append(element("h4", note.title),
      element("p", `${note.recommendation ? "Recommendation" : "Inhabitant’s note"} · ${note.source} · passage ${note.page}`, "muted"),
      element("p", note.body), source(note));
    panel.append(card);
  }
  const marks = report.bookmarks ?? [];
  if (marks.length) {
    panel.append(element("h3", "Bookmarks"));
    for (const mark of marks) {
      const book = books.find(item => item.id === mark.book);
      panel.append(element("p", (book?.title ?? mark.book) + " · passage " + (mark.page + 1), "muted"));
    }
  }
  return panel;
}
