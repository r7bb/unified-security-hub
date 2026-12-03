// Seeded vulnerable servlet code for the B5 benchmark. Every vulnerable line ends with a USH-SEED marker that names
// its entry in ../expected.json. This code is scanned as data only; it is never compiled or run.
import java.sql.ResultSet;
import java.sql.Statement;
import javax.servlet.http.HttpServletRequest;

class Users {
    ResultSet find(HttpServletRequest req, Statement stmt) throws Exception {
        String query = "SELECT * FROM users WHERE id = " + req.getParameter("id");
        return stmt.executeQuery(query); // USH-SEED: java-sqli
    }

    void backup(HttpServletRequest req) throws Exception {
        Runtime.getRuntime().exec("tar czf backup.tgz " + req.getParameter("dir")); // USH-SEED: java-cmdi
    }
}
