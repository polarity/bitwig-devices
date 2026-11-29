import java.io.BufferedReader;
import java.io.InputStreamReader;
import java.lang.reflect.InvocationTargetException;
import java.nio.charset.StandardCharsets;

/** Evaluates panel expressions against a pinned Bitwig 6.1.3 or 6.1.7 JAR. */
public class PanelExpressionProbe {
    public static void main(String[] args) throws Exception {
        boolean current = switch (System.getProperty("nitro.frontend", "windows-6.1.3")) {
            case "windows-6.1.3" -> false;
            case "windows-6.1.7" -> true;
            default -> throw new IllegalArgumentException("Unknown panel expression frontend");
        };
        // Original structural mappings, bound to the repository's pinned JARs.
        var parser = Class.forName(current ? "com.bitwig.ramona.expression.parser.bNN" : "com.bitwig.ramona.expression.parser.AA");
        var node = Class.forName(current ? "com.bitwig.ramona.expression.vQq" : "com.bitwig.ramona.expression.PaU");
        var scope = Class.forName(current ? "com.bitwig.ramona.expression.Gcs" : "com.bitwig.ramona.expression.nQp");
        var environment = Class.forName(current ? "com.bitwig.ramona.expression.eval.YjF" : "com.bitwig.ramona.expression.eval.BkR");
        var parse = parser.getMethod(current ? "beI" : "vhT", String.class);
        var resolve = node.getMethod(current ? "MgQ" : "kpO", scope);
        var evaluate = node.getMethod(current ? "beI" : "vhT", Class.forName(current ? "com.bitwig.ramona.expression.VcC" : "com.bitwig.ramona.expression.tEw"));
        var visitorType = Class.forName(current ? "com.bitwig.ramona.expression.eval.PPR" : "com.bitwig.ramona.expression.eval.BJf");
        var values = environment.getConstructor().newInstance();
        var context = environment.getMethod(current ? "BBg" : "k31").invoke(values);
        var bind = environment.getMethod(current ? "beI" : "vhT", String.class, Object.class);
        var visitor = visitorType.getConstructor(environment).newInstance(values);

        // Tab-separated bindings, then the expression. A fresh probe is used for each batch.
        try (var input = new BufferedReader(new InputStreamReader(System.in, StandardCharsets.UTF_8))) {
            for (String line; (line = input.readLine()) != null;) {
                var fields = line.split("\t");
                var source = fields[fields.length - 1];
                try {
                    for (int i = 0; i < fields.length - 1; i++) {
                        var entry = fields[i].split("=", 2);
                        Object value = switch (entry[1]) {
                            case "true" -> Boolean.TRUE;
                            case "false" -> Boolean.FALSE;
                            default -> Double.valueOf(entry[1]);
                        };
                        bind.invoke(values, entry[0], value);
                    }
                    var expression = resolve.invoke(parse.invoke(null, source), context);
                    System.out.println(evaluate.invoke(expression, visitor));
                } catch (InvocationTargetException failure) {
                    System.out.println("ERROR: " + failure.getCause());
                }
            }
        }
    }
}
