package @PKG@.support;

import java.util.List;
import java.util.Map;

/** One case recorded on the old system: inputs, the stores before, and what must come out. Decimals are exact
 *  strings ("1234.56"); fixed text keeps its padding. */
public record EquivalenceCase(String name, Map<String, Object> inputs, Map<String, Object> outputs,
                              Map<String, Map<String, List<Map<String, Object>>>> stores, String raises) {}
