package controllers;

import auth.AuthUtils;
import auth.Authenticator;
import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.node.ObjectNode;
import com.linkedin.common.urn.DatasetUrn;
import com.typesafe.config.Config;
import java.net.URI;
import java.net.http.HttpClient;
import java.net.http.HttpRequest;
import java.net.http.HttpResponse;
import java.time.Duration;
import java.util.Set;
import java.util.concurrent.CompletableFuture;
import java.util.concurrent.CompletionStage;
import javax.inject.Inject;
import javax.inject.Singleton;
import play.libs.Json;
import play.mvc.Controller;
import play.mvc.Http;
import play.mvc.Result;
import play.mvc.Security;

/** Delegates the signed-in user's token only to a configured, trusted operations adapter. */
@Singleton
public final class LakehouseController extends Controller {
  private static final Set<String> READ_FIELDS =
      Set.of("urn", "offset", "limit", "filters", "sort", "descending", "scope");
  private static final Set<String> FILTERS =
      Set.of(
          "search",
          "catalog",
          "schema",
          "domain",
          "owner",
          "environment",
          "workload",
          "status",
          "minScore",
          "maxScore",
          "from",
          "to");
  private static final Set<String> TOPICS =
      Set.of(
          "health",
          "partitions",
          "snapshots",
          "manifests",
          "storage",
          "queries",
          "users",
          "maintenance",
          "impact");
  private final URI adapter;
  private final HttpClient client;

  @Inject
  public LakehouseController(Config config) {
    this(
        config,
        HttpClient.newBuilder()
            .connectTimeout(Duration.ofSeconds(3))
            .followRedirects(HttpClient.Redirect.NEVER)
            .build());
  }

  LakehouseController(Config config, HttpClient client) {
    this.client = client;
    adapter =
        config.hasPath("lakehouse.adapterUrl")
            ? URI.create(config.getString("lakehouse.adapterUrl"))
            : null;
    if (adapter != null
        && (!"https".equals(adapter.getScheme())
            || adapter.getHost() == null
            || adapter.getUserInfo() != null
            || adapter.getRawQuery() != null
            || adapter.getRawFragment() != null
            || !adapter.getPath().endsWith("/"))) {
      throw new IllegalArgumentException(
          "lakehouse.adapterUrl requires an HTTPS base URL ending in /");
    }
  }

  @Security.Authenticated(Authenticator.class)
  public CompletionStage<Result> execute(String action, Http.Request request) {
    if (!AuthUtils.hasValidSessionCookie(request)) return completed(unauthorized());
    if (request.getHeaders().get("X-DataHub-Lakehouse").filter("1"::equals).isEmpty()
        || request
            .getHeaders()
            .get("Sec-Fetch-Site")
            .filter(site -> !"same-origin".equals(site))
            .isPresent()) {
      return completed(forbidden());
    }
    if (adapter == null) return completed(status(503));
    String token = request.session().data().get(AuthUtils.SESSION_COOKIE_GMS_TOKEN_NAME);
    String actor = request.session().data().get(AuthUtils.ACTOR);
    if (token.isBlank()) return completed(unauthorized());
    JsonNode input = request.body().asJson();
    String permission = permission(action, input);
    if (permission == null) return completed(badRequest());

    ObjectNode scope =
        Json.newObject()
            .put("action", action)
            .put("permission", permission)
            .put("actor", actor)
            .put("urn", input.path("urn").asText(""));
    // The adapter validates the delegated token and returns the exact authorized scope.
    // It must apply row-level access again at read/write time, including aggregate queries.
    return post("authorize", scope, token, 4)
        .thenCompose(
            grant -> {
              int granted = grant.statusCode();
              if (granted == 401 || granted == 403) return completed(status(granted));
              if (granted != 200) return completed(status(502));
              if (!scope.equals(Json.parse(grant.body()))) return completed(forbidden());
              return post(action, input, token, action.equals("analysis") ? 40 : 12)
                  .thenApply(
                      response -> {
                        int code = response.statusCode();
                        if (code == 401 || code == 403 || code == 409 || code == 422 || code == 429)
                          return status(code);
                        if (code != 200) return status(502);
                        JsonNode result = Json.parse(response.body());
                        if (!result.isObject() || !result.path("urn").equals(input.path("urn")))
                          return status(502);
                        return ok(result).withHeader("Cache-Control", "private, no-store");
                      });
            })
        .exceptionally(error -> status(502));
  }

  private static CompletionStage<Result> completed(Result result) {
    return CompletableFuture.completedFuture(result);
  }

  private CompletableFuture<HttpResponse<String>> post(
      String action, JsonNode body, String token, int seconds) {
    HttpRequest request =
        HttpRequest.newBuilder(adapter.resolve("v1/" + action))
            .header("Authorization", "Bearer " + token)
            .header("Content-Type", "application/json")
            .timeout(Duration.ofSeconds(seconds))
            .POST(HttpRequest.BodyPublishers.ofString(body.toString()))
            .build();
    return client.sendAsync(
        request,
        HttpResponse.BodyHandlers.limiting(HttpResponse.BodyHandlers.ofString(), 2_000_000));
  }

  static String permission(String action, JsonNode body) {
    if (body == null || !body.isObject() || body.toString().length() > 8192) return null;
    boolean dataset = body.has("urn");
    if (dataset) {
      try {
        DatasetUrn urn = DatasetUrn.createFromString(body.path("urn").asText());
        if (!"iceberg".equals(urn.getPlatformEntity().getPlatformNameEntity())) return null;
      } catch (Exception invalid) {
        return null;
      }
    }
    if ("analysis".equals(action)) {
      String topic = body.path("topic").asText();
      if (!dataset || body.size() != 2 || !TOPICS.contains(topic)) return null;
      return "analyze." + topic;
    }
    if ("save-policy".equals(action)) {
      if (dataset
          || !Set.of("threshold", "rule").contains(body.path("kind").asText())
          || !body.path("active").isBoolean()
          || body.size() != 5
          || !body.path("id").asText().matches("[a-zA-Z0-9_.-]{1,100}")
          || !body.path("version").isTextual()
          || body.path("version").asText().isBlank()
          || !body.path("values").isObject()) return null;
      for (var entry : body.path("values").properties()) {
        if (!entry.getKey().matches("[a-zA-Z0-9_.-]{1,100}")
            || !entry.getValue().isNumber()
            || !Double.isFinite(entry.getValue().asDouble())) return null;
      }
      return "editPolicies";
    }
    for (var field : body.properties()) if (!READ_FIELDS.contains(field.getKey())) return null;
    if (!body.path("limit").isInt()
        || body.path("limit").intValue() != 20
        || !body.path("offset").isInt()
        || body.path("offset").intValue() < 0
        || !body.path("filters").isObject()
        || (body.has("descending") && !body.path("descending").isBoolean())
        || (body.has("sort") && !body.path("sort").asText().matches("[a-zA-Z]{1,48}"))
        || (body.has("scope")
            && (!action.equals("partitions")
                || !Set.of("latest", "lastTen").contains(body.path("scope").asText()))))
      return null;
    for (var filter : body.path("filters").properties()) {
      if (!FILTERS.contains(filter.getKey())
          || !filter.getValue().isTextual()
          || filter.getValue().textValue().length() > 256) return null;
    }
    String privilege =
        switch (action) {
          case "overview", "tables", "insights" -> dataset ? null : "viewMetrics";
          case "health", "files" -> dataset ? "viewMetrics" : null;
          case "partitions", "snapshots", "manifests", "storage" -> "viewMetrics";
          case "queries" -> "viewQueries";
          case "users" -> "viewUsers";
          case "maintenance" -> "viewMaintenance";
          case "policies" -> dataset ? null : "viewPolicies";
          default -> null;
        };
    return privilege == null ? null : privilege + (dataset ? ".dataset" : ".organization");
  }
}
