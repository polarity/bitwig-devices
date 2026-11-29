import java.lang.reflect.InvocationTargetException;
import java.lang.reflect.Modifier;
import java.nio.file.Files;
import java.nio.file.Path;

/** Check the exact reader for the bytes extracted from each built Nitro atom. */
public class NitroReadProbe {
    public static void main(String[] args) throws Exception {
        Class<?> type = Class.forName("com.bitwig.nitro.NitroFile");
        for (var method : type.getDeclaredMethods()) {
            if (!Modifier.isStatic(method.getModifiers()) || method.getReturnType() != type
                    || method.getParameterCount() != 1 || method.getParameterTypes()[0] != byte[].class) {
                continue;
            }
            method.setAccessible(true);
            for (String path : args) {
                try {
                    method.invoke(null, Files.readAllBytes(Path.of(path)));
                } catch (InvocationTargetException failure) {
                    throw new IllegalArgumentException("Nitro reader rejected " + path, failure.getCause());
                }
            }
            return;
        }
        throw new IllegalStateException("Nitro binary reader not found on the classpath");
    }
}
