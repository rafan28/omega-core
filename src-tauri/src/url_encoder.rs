//! URL Encoder for Google Search queries.
//!
//! Compliant with RFC 3986 percent-encoding for URI query parameters.
//! Safely handles spaces, &, #, +, quotes, slashes, unicode, etc.
//! Rejects empty or whitespace-only queries.

/// Percent-encode a string for use as a URI query parameter value.
/// Unreserved characters (RFC 3986 section 2.3): ALPHA, DIGIT, '-', '.', '_', '~'.
/// All other characters (including spaces, quotes, &, #, +, and non-ASCII UTF-8 bytes)
/// are percent-encoded.
pub fn encode_query_param(input: &str) -> String {
    let mut encoded = String::with_capacity(input.len() * 3);
    for b in input.as_bytes() {
        match *b {
            b'a'..=b'z' | b'A'..=b'Z' | b'0'..=b'9' | b'-' | b'.' | b'_' | b'~' => {
                encoded.push(*b as char);
            }
            b' ' => {
                // In URL query parameters, '+' or '%20' are standard; %20 is unambiguous
                encoded.push_str("%20");
            }
            byte => {
                encoded.push('%');
                encoded.push_str(&format!("{:02X}", byte));
            }
        }
    }
    encoded
}

/// Build a Google search URL from a raw user query.
/// Returns None if the query is empty or whitespace-only.
pub fn build_google_search_url(query: &str) -> Option<String> {
    let trimmed = query.trim();
    if trimmed.is_empty() {
        return None;
    }
    let encoded = encode_query_param(trimmed);
    Some(format!("https://www.google.com/search?q={}", encoded))
}

/// Resolve a query into a target URL.
/// If the query is an explicit URL (http/https) or a valid domain name
/// (e.g. youtube.com, github.com), returns direct navigation URL.
/// Otherwise, formats as a Google search query.
pub fn resolve_navigation_url(input: &str) -> Option<String> {
    let trimmed = input.trim();
    if trimmed.is_empty() {
        return None;
    }
    if trimmed.starts_with("http://") || trimmed.starts_with("https://") {
        return Some(trimmed.to_string());
    }
    // Check if it's a domain-like string (e.g. youtube.com, www.google.com)
    if (trimmed.starts_with("www.")
        || trimmed.contains(".com")
        || trimmed.contains(".org")
        || trimmed.contains(".net")
        || trimmed.contains(".io")
        || trimmed.contains(".dev")
        || trimmed.contains(".tv")
        || trimmed.contains(".co.")
        || trimmed.contains(".edu")
        || trimmed.contains(".gov")
        || trimmed.contains(".ai")
        || trimmed.contains(".in")
        || trimmed.contains(".app")
        || trimmed.contains(".me")
        || trimmed.contains(".info"))
        && !trimmed.contains(' ')
    {
        return Some(format!("https://{}", trimmed));
    }
    build_google_search_url(trimmed)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn test_rejects_empty_and_whitespace() {
        assert_eq!(build_google_search_url(""), None);
        assert_eq!(build_google_search_url("   "), None);
        assert_eq!(build_google_search_url("\t\n  \r"), None);
    }

    #[test]
    fn test_encodes_spaces() {
        let url = build_google_search_url("rust tauri desktop").unwrap();
        assert_eq!(url, "https://www.google.com/search?q=rust%20tauri%20desktop");
    }

    #[test]
    fn test_encodes_special_symbols() {
        // &, #, +, quotes, question marks, slashes
        let query = "C++ & C# \"exact match\" 50% + 50%";
        let url = build_google_search_url(query).unwrap();
        assert_eq!(
            url,
            "https://www.google.com/search?q=C%2B%2B%20%26%20C%23%20%22exact%20match%22%2050%25%20%2B%2050%25"
        );
    }

    #[test]
    fn test_encodes_unicode() {
        let query = "café crème & 日本語";
        let url = build_google_search_url(query).unwrap();
        // 'é' is 0xC3 0xA9 in UTF-8
        assert!(url.contains("%C3%A9"));
        // '日' is 0xE6 0x97 0xA5
        assert!(url.contains("%E6%97%A5"));
        assert!(url.starts_with("https://www.google.com/search?q="));
    }

    #[test]
    fn test_encodes_very_long_input() {
        let long_word = "a".repeat(1000);
        let query = format!("search {}", long_word);
        let url = build_google_search_url(&query).unwrap();
        assert!(url.starts_with("https://www.google.com/search?q=search%20"));
        assert_eq!(url.len(), "https://www.google.com/search?q=search%20".len() + 1000);
    }

    #[test]
    fn test_resolves_direct_urls_and_domains() {
        assert_eq!(
            resolve_navigation_url("https://youtube.com").unwrap(),
            "https://youtube.com"
        );
        assert_eq!(
            resolve_navigation_url("http://localhost:3000").unwrap(),
            "http://localhost:3000"
        );
        assert_eq!(
            resolve_navigation_url("youtube.com").unwrap(),
            "https://youtube.com"
        );
        assert_eq!(
            resolve_navigation_url("www.github.com").unwrap(),
            "https://www.github.com"
        );
        // Normal text queries still route to Google
        assert_eq!(
            resolve_navigation_url("youtube tutorial").unwrap(),
            "https://www.google.com/search?q=youtube%20tutorial"
        );
    }
}
