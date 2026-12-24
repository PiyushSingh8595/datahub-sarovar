package controllers;

import static org.junit.jupiter.api.Assertions.*;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.Mockito.*;

import auth.AuthUtils;
import com.fasterxml.jackson.databind.node.ObjectNode;
import com.typesafe.config.ConfigFactory;
import java.net.http.HttpClient;
import java.net.http.HttpRequest;
import java.net.http.HttpResponse;
import java.util.Map;
import java.util.concurrent.CompletableFuture;
import org.junit.jupiter.api.Test;
import org.mockito.ArgumentCaptor;
import play.libs.Json;
import play.mvc.Http;

class LakehouseControllerTest {
  private static final String ACTOR = "urn:li:corpuser:example";
  private static final String URN =
      "urn:li:dataset:(urn:li:dataPlatform:iceberg,catalog.db.events,PROD)";

  private ObjectNode read() {
    ObjectNode body = Json.newObject().put("offset", 0).put("limit", 20);
    body.putObject("filters");
    return body;
  }

  @Test
  void scopesPermissionsAndRejectsUnsupportedActions() {
    assertEquals("viewMetrics.organization", LakehouseController.permission("overview", read()));
    assertEquals(
        "viewUsers.dataset", LakehouseController.permission("users", read().put("urn", URN)));
    assertNull(LakehouseController.permission("health", read()));
    assertNull(
        LakehouseController.permission(
            "users", read().put("urn", URN.replace("iceberg", "trino"))));
    assertNull(LakehouseController.permission("queries", read().put("limit", 50000)));
    assertNull(LakehouseController.permission("maintenance", read().put("sql", "untrusted")));
    for (String action : new String[] {"request", "approve", "execute", "export", "../admin"}) {
      assertNull(LakehouseController.permission(action, read()));
    }
  }

  @Test
  void limitsAnalysisToServerSelectedEvidence() {
    ObjectNode input = Json.newObject().put("urn", URN).put("topic", "users");
    assertEquals("analyze.users", LakehouseController.permission("analysis", input));
    assertNull(LakehouseController.permission("analysis", input.put("prompt", "untrusted")));
  }

  @Test
  void requiresVersionForChanges() {
    ObjectNode edit =
        Json.newObject().put("kind", "threshold").put("id", "TARGET_MB").put("active", true);
    edit.putObject("values").put("size", 512);
    assertNull(LakehouseController.permission("save-policy", edit));
    assertEquals(
        "editPolicies", LakehouseController.permission("save-policy", edit.put("version", "1")));
    assertNull(LakehouseController.permission("save-policy", edit.put("actor", "other")));
  }

  @Test
  void failsClosedWithoutSessionOrAdapter() {
    LakehouseController controller = new LakehouseController(ConfigFactory.empty());
    Http.RequestBuilder request =
        new Http.RequestBuilder().header("Authorization", "Bearer untrusted");
    assertEquals(
        401, controller.execute("overview", request.build()).toCompletableFuture().join().status());
    String actor = "urn:li:corpuser:example";
    request
        .session(AuthUtils.createSessionMap(actor, "example"))
        .cookie(Http.Cookie.builder(AuthUtils.ACTOR, actor).build());
    assertEquals(
        403, controller.execute("overview", request.build()).toCompletableFuture().join().status());
    request.header("X-DataHub-Lakehouse", "1");
    assertEquals(
        503, controller.execute("overview", request.build()).toCompletableFuture().join().status());
    request.header("Sec-Fetch-Site", "cross-site");
    assertEquals(
        403, controller.execute("overview", request.build()).toCompletableFuture().join().status());
    assertThrows(
        IllegalArgumentException.class,
        () ->
            new LakehouseController(
                ConfigFactory.parseMap(Map.of("lakehouse.adapterUrl", "http://example.org/"))));
  }

  @Test
  void deniesAMismatchedGrantWithoutCallingTheOperation() {
    HttpClient client = mock(HttpClient.class);
    LakehouseController controller = controllerWithAdapter(client);
    var wrongScope = adapterResponse(200, grant("viewUsers.organization"));
    when(client.sendAsync(
            any(HttpRequest.class),
            org.mockito.ArgumentMatchers.<HttpResponse.BodyHandler<String>>any()))
        .thenReturn(wrongScope);

    assertEquals(
        403, controller.execute("users", userRequest()).toCompletableFuture().join().status());
    ArgumentCaptor<HttpRequest> sent = ArgumentCaptor.forClass(HttpRequest.class);
    verify(client).sendAsync(sent.capture(), any());
    assertEquals("/v1/authorize", sent.getValue().uri().getPath());
  }

  @Test
  void tellsAnOutageFromADenial() {
    for (Map.Entry<Integer, Integer> code :
        Map.of(401, 401, 403, 403, 429, 502, 502, 502).entrySet()) {
      HttpClient client = mock(HttpClient.class);
      var answer = adapterResponse(code.getKey(), Json.newObject());
      when(client.sendAsync(
              any(HttpRequest.class),
              org.mockito.ArgumentMatchers.<HttpResponse.BodyHandler<String>>any()))
          .thenReturn(answer);
      assertEquals(
          code.getValue(),
          controllerWithAdapter(client)
              .execute("users", userRequest())
              .toCompletableFuture()
              .join()
              .status());
    }
  }

  @Test
  void delegatesTheSessionBearerAndRejectsAnUnexpectedResponseDataset() {
    HttpClient client = mock(HttpClient.class);
    LakehouseController controller = controllerWithAdapter(client);
    var allowed = adapterResponse(200, grant("viewUsers.dataset"));
    var wrongDataset =
        adapterResponse(200, Json.newObject().put("urn", URN.replace("PROD", "DEV")));
    when(client.sendAsync(
            any(HttpRequest.class),
            org.mockito.ArgumentMatchers.<HttpResponse.BodyHandler<String>>any()))
        .thenReturn(allowed, wrongDataset);

    assertEquals(
        502, controller.execute("users", userRequest()).toCompletableFuture().join().status());
    ArgumentCaptor<HttpRequest> sent = ArgumentCaptor.forClass(HttpRequest.class);
    verify(client, times(2)).sendAsync(sent.capture(), any());
    assertEquals("/v1/users", sent.getAllValues().get(1).uri().getPath());
    for (HttpRequest request : sent.getAllValues()) {
      assertEquals(
          "Bearer session-token", request.headers().firstValue("Authorization").orElseThrow());
    }
  }

  private Http.Request userRequest() {
    return new Http.RequestBuilder()
        .session(AuthUtils.createSessionMap(ACTOR, "session-token"))
        .cookie(Http.Cookie.builder(AuthUtils.ACTOR, ACTOR).build())
        .header("Authorization", "Bearer browser-supplied")
        .header("X-DataHub-Lakehouse", "1")
        .bodyJson(read().put("urn", URN))
        .build();
  }

  private static LakehouseController controllerWithAdapter(HttpClient client) {
    return new LakehouseController(
        ConfigFactory.parseMap(Map.of("lakehouse.adapterUrl", "https://example.org/")), client);
  }

  private static ObjectNode grant(String scope) {
    return Json.newObject()
        .put("action", "users")
        .put("permission", scope)
        .put("actor", ACTOR)
        .put("urn", URN);
  }

  @SuppressWarnings("unchecked")
  private static CompletableFuture<HttpResponse<String>> adapterResponse(
      int status, ObjectNode body) {
    HttpResponse<String> response = mock(HttpResponse.class);
    when(response.statusCode()).thenReturn(status);
    when(response.body()).thenReturn(body.toString());
    return CompletableFuture.completedFuture(response);
  }
}
