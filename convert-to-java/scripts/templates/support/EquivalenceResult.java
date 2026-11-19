package @PKG@.support;

import java.util.List;
import java.util.Map;

/** What the converted unit produced for one case, in the same shape as EquivalenceCase. */
public record EquivalenceResult(Map<String, Object> outputs, Map<String, List<Map<String, Object>>> storesAfter,
                                String raised) {}
