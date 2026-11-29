import java.lang.reflect.Field;
import java.lang.reflect.Method;
import java.lang.reflect.Modifier;
import java.nio.file.Files;
import java.nio.file.Path;

/**
 * Read exact embedded atom storage through a pinned Bitwig code-source factory.
 * Usage: NitroStorageProbe <6.1.3|6.1.4|6.1.7> <text|binary> <storage> <ast-out>
 *
 * The caller checks the JAR hashes. This exercises the native storage envelope
 * and source/AST reader, without document deserialization, semantic analysis,
 * application startup, native JIT, or audio. No cipher key is read or printed.
 */
public class NitroStorageProbe {
    public static void main(String[] args) throws Exception {
        if (args.length != 4 || !(args[1].equals("text") || args[1].equals("binary"))) {
            throw new IllegalArgumentException("Expected version, text|binary, storage file, AST output");
        }
        String[] names = switch (args[0]) {
            case "6.1.3" -> new String[] {"azQ", "BFu", "jRZ"};
            case "6.1.4" -> new String[] {"BgP", "dEI", "uWE"};
            case "6.1.7" -> new String[] {"TLG", "JTf", "y3f"};
            default -> throw new IllegalArgumentException("Unmapped Windows Nitro atom version");
        };
        Class<?> atomClass = Class.forName(names[0]);
        // As in NitroSemanticProbe, the outer atom supplies identity only.
        Field unsafeField = Class.forName("sun.misc.Unsafe").getDeclaredField("theUnsafe");
        unsafeField.setAccessible(true);
        Object unsafe = unsafeField.get(null);
        Object atom = unsafe.getClass().getMethod("allocateInstance", Class.class).invoke(unsafe, atomClass);
        Field storage = null;
        for (Field field : atomClass.getSuperclass().getDeclaredFields()) {
            if (field.getType() == byte[].class && !Modifier.isStatic(field.getModifiers())) {
                if (storage != null) {
                    throw new IllegalStateException("Ambiguous atom storage field");
                }
                storage = field;
            }
        }
        if (storage == null) {
            throw new IllegalStateException("Atom storage field not found");
        }
        storage.setAccessible(true);
        storage.set(atom, Files.readAllBytes(Path.of(args[2])));
        Method factory = atomClass.getDeclaredMethod(names[args[1].equals("text") ? 1 : 2], String.class);
        factory.setAccessible(true);
        Object source = factory.invoke(atom, "(embedded-storage-probe)");
        Class<?> nitroFile = Class.forName("com.bitwig.nitro.NitroFile");
        Method read = null;
        for (Method method : factory.getReturnType().getMethods()) {
            if (method.getReturnType() == nitroFile && method.getParameterCount() == 0) {
                if (read != null) {
                    throw new IllegalStateException("Ambiguous code-source reader");
                }
                read = method;
            }
        }
        if (read == null) {
            throw new IllegalStateException("Code-source reader not found");
        }
        Object parsed = read.invoke(source);
        Method serialize = null;
        for (Method method : nitroFile.getDeclaredMethods()) {
            if (!Modifier.isStatic(method.getModifiers()) && method.getParameterCount() == 0
                    && method.getReturnType() == byte[].class) {
                if (serialize != null) {
                    throw new IllegalStateException("Ambiguous AST serializer");
                }
                serialize = method;
            }
        }
        if (serialize == null) {
            throw new IllegalStateException("AST serializer not found");
        }
        serialize.setAccessible(true);
        byte[] ast = (byte[]) serialize.invoke(parsed);
        Files.write(Path.of(args[3]), ast);
        System.out.println("OK: native " + args[0] + " " + args[1] + " storage reader");
    }
}
