import java.io.BufferedReader;
import java.io.InputStreamReader;
import java.lang.reflect.InvocationTargetException;

/** Parse native display-point press/release scripts with Windows Bitwig 6.1.7. */
public class PanelScriptProbe {
    public static void main(String[] args) throws Exception {
        var parse = Class.forName("com.bitwig.ramona.script.YEs").getMethod("BBg", String.class);
        try (var input = new BufferedReader(new InputStreamReader(System.in))) {
            for (String line; (line = input.readLine()) != null;) {
                try {
                    parse.invoke(null, line);
                    System.out.println("OK");
                } catch (InvocationTargetException failure) {
                    System.out.println("ERROR: " + failure.getCause());
                }
            }
        }
    }
}
