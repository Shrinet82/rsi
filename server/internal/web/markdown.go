package web

import (
	"bytes"
	"html/template"
	"net/url"
	"strings"

	"github.com/yuin/goldmark"
	"github.com/yuin/goldmark/ast"
	"github.com/yuin/goldmark/extension"
	"github.com/yuin/goldmark/renderer"
	"github.com/yuin/goldmark/renderer/html"
	"github.com/yuin/goldmark/text"
	"github.com/yuin/goldmark/util"
)

// md renders ticket text safely (product_design.md section 10): raw HTML is escaped, links allow only http, https,
// mailto and relative targets, and images are shown as links, so no page loads anything from elsewhere.
var md = goldmark.New(
	goldmark.WithExtensions(extension.GFM),
	goldmark.WithRendererOptions(html.WithHardWraps(), renderer.WithNodeRenderers(util.Prioritized(safeNodes{}, 100))),
)

type safeNodes struct{}

func (safeNodes) RegisterFuncs(reg renderer.NodeRendererFuncRegisterer) {
	reg.Register(ast.KindImage, renderImageAsLink)
	reg.Register(ast.KindLink, renderLink)
	reg.Register(ast.KindAutoLink, renderAutoLink)
	reg.Register(ast.KindRawHTML, renderRawAsText)
	reg.Register(ast.KindHTMLBlock, renderRawAsText)
}

// renderRawAsText shows HTML that people typed as literal text, so nothing they wrote disappears.
func renderRawAsText(w util.BufWriter, src []byte, n ast.Node, entering bool) (ast.WalkStatus, error) {
	if !entering {
		return ast.WalkContinue, nil
	}
	var segs *text.Segments
	switch v := n.(type) {
	case *ast.RawHTML:
		segs = v.Segments
	case *ast.HTMLBlock:
		segs = v.Lines()
		_, _ = w.WriteString("<p>")
		defer func() { _, _ = w.WriteString("</p>\n") }()
	}
	for i := 0; i < segs.Len(); i++ {
		seg := segs.At(i)
		_, _ = w.Write(util.EscapeHTML(seg.Value(src)))
	}
	if b, ok := n.(*ast.HTMLBlock); ok && b.HasClosure() {
		_, _ = w.Write(util.EscapeHTML(b.ClosureLine.Value(src)))
	}
	return ast.WalkSkipChildren, nil
}

func safeURL(raw string) (string, bool) {
	u, err := url.Parse(strings.TrimSpace(raw))
	if err != nil {
		return "", false
	}
	switch strings.ToLower(u.Scheme) {
	case "http", "https", "mailto":
		return u.String(), true
	case "":
		return u.String(), u.Host == "" // relative only; no protocol-relative //host links
	}
	return "", false
}

func openLink(w util.BufWriter, dest string) {
	_, _ = w.WriteString(`<a href="`)
	_, _ = w.Write(util.EscapeHTML([]byte(dest)))
	_, _ = w.WriteString(`" rel="nofollow noopener noreferrer">`)
}

func renderLink(w util.BufWriter, _ []byte, n ast.Node, entering bool) (ast.WalkStatus, error) {
	dest, ok := safeURL(string(n.(*ast.Link).Destination))
	switch {
	case entering && ok:
		openLink(w, dest)
	case !entering && ok:
		_, _ = w.WriteString("</a>")
	}
	return ast.WalkContinue, nil // an unsafe link keeps its text, without the link
}

func renderAutoLink(w util.BufWriter, src []byte, n ast.Node, entering bool) (ast.WalkStatus, error) {
	if !entering {
		return ast.WalkContinue, nil
	}
	l := n.(*ast.AutoLink)
	label := l.Label(src)
	dest := string(l.URL(src))
	if l.AutoLinkType == ast.AutoLinkEmail && !strings.HasPrefix(strings.ToLower(dest), "mailto:") {
		dest = "mailto:" + dest
	}
	if safe, ok := safeURL(dest); ok {
		openLink(w, safe)
		_, _ = w.Write(util.EscapeHTML(label))
		_, _ = w.WriteString("</a>")
		return ast.WalkContinue, nil
	}
	_, _ = w.Write(util.EscapeHTML(label))
	return ast.WalkContinue, nil
}

func renderImageAsLink(w util.BufWriter, src []byte, n ast.Node, entering bool) (ast.WalkStatus, error) {
	if !entering {
		return ast.WalkContinue, nil
	}
	img := n.(*ast.Image)
	alt := strings.TrimSpace(string(nodeText(img, src)))
	if alt == "" {
		alt = "image"
	}
	if dest, ok := safeURL(string(img.Destination)); ok {
		openLink(w, dest)
		_, _ = w.WriteString("Image: ")
		_, _ = w.Write(util.EscapeHTML([]byte(alt)))
		_, _ = w.WriteString("</a>")
	} else {
		_, _ = w.Write(util.EscapeHTML([]byte(alt)))
	}
	return ast.WalkSkipChildren, nil
}

func nodeText(n ast.Node, src []byte) []byte {
	var b bytes.Buffer
	_ = ast.Walk(n, func(c ast.Node, entering bool) (ast.WalkStatus, error) {
		if t, ok := c.(*ast.Text); ok && entering {
			b.Write(t.Segment.Value(src))
		}
		return ast.WalkContinue, nil
	})
	return b.Bytes()
}

// markdown renders s to HTML that is safe to embed.
func markdown(s string) template.HTML {
	var b bytes.Buffer
	if err := md.Convert([]byte(s), &b); err != nil {
		return template.HTML(template.HTMLEscapeString(s)) //nolint:gosec // escaped
	}
	return template.HTML(b.String()) //nolint:gosec // goldmark escapes raw HTML (no WithUnsafe) and our renderers vet every URL
}
